"""Build a disposable VR player scenario for Autotest. Never starts MO2 or the game."""
import argparse
import json
import re
import struct
import sys
from math import cos, isfinite, radians, sin
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'contacts'))
from contact_scene import frame as wand_frame, listener, wand_positions

PLAYER = {'form': '0x00000014'}
PLAYER_BASE = {'form': '0x00000007'}
HIMBO_ARMOR = ' (00000D67)[0]/ (00000D64) [75%]'
# MorphBench 0.11.0 at 75% weight. ArmsSide has no deltas on these vertices.
HIMBO_POINTS = {0: (23.82426834, .79820287, 79.80885315),
                734: (-11.16654015, -.08947992, 70.92584991),
                14596: (-7.55763578, 4.92191696, 66.67437744)}
NORD, WOLF = '0x00013746', '0x000CDD84'
INITIALIZER, TIMER = {'form': '0x0004B2D9'}, {'form': '0x0002BA16'}
GEAR = {'form': '0x000CDD86'}
NODES = ['NPC Root [Root]', 'NPC Head [Head]', 'NPC Neck [Neck]', 'NPC Spine2 [Spn2]',
         'NPC L Hand [LHnd]', 'NPC R Hand [RHnd]', 'NPC L Hand [XHnd]', 'NPC L Clavicle [XClv]', 'SHIELD']
# One deliberate input key. The distribution plugin owns the output key.
INPUTS = {
    'female': ('CLAW.3BA.2.48.Geometry1', 'Breasts', 0.25, 'CLAWTorsoBreastSize'),
    'male': ('CLAW.HIMBO.5.8.Geometry1', 'ArmsSide', 0.5, 'CLAWArmGirth'),
}
KEY = 'CLAW.AdapterTest'
OWNER = 'CLAW.Distribution'


def human_family(sex, vanilla):
    return f'CLAW.Vanilla{sex.title()}.Weight1' if vanilla else INPUTS[sex][0]


DIRECTIONS = (('forward', 0, 23), ('down', 25, 23), ('level', 0, 20))
LOOKS = {'up': (-35, 0), 'left': (0, 55), 'right': (0, -55), 'deep': (60, 0), 'feet': (75, 0)}
RETURN_SAMPLES = 24
PROBES = {'body': [0, 700, 951, 9980, 12681], 'fur_arms': [0, 23, 524, 1055]}
GEOMETRY_VERSION = '1.1.2'


CAMERA_SAMPLES = (8, 10, 12)


def directions(sweep, camera_samples=False):
    turns = tuple((name, pitch, 23) for name, (pitch, _) in LOOKS.items()) if sweep else ()
    if camera_samples == 'chest':
        turns = tuple(pose for pose in turns if pose[0] in ('deep', 'feet'))
    poses = DIRECTIONS[:2] + turns + DIRECTIONS[2:]
    # The bracketed sweep adds 78 calls. Retain all eight poses and all
    # settling frames inside the ordinary, unmodified Beast Form timer.
    if camera_samples:
        return tuple((name, pitch, CAMERA_SAMPLES[-1] + 1) for name, pitch, _ in poses)
    return poses


def step(name, tool, args, checks, **options):
    return {'name': name, 'tool': tool, 'args': args, 'assert': [
        {'path': field, 'equals': value} for field, value in checks.items()], **options}


def call(name, script, function, *args, target=None, expected=None, wait=0):
    command = dict(action='call', script=script, function=function, args=list(args), timeoutMs=6000)
    if target:
        command['self'] = target
    checks = {'called': True}
    if expected is not None:
        checks['returned.formId' if function == 'GetRace' else 'returned'] = expected
    return step(name, 'papyrus', command, checks, timeout=wait or 20,
                **({'poll': True, 'guardWorld': True} if wait else {}))


def claw(name, function, *args, **checks):
    return call(name, 'CLAWDistributionNative', function, PLAYER, *args, **checks)


def geometry(name, selection=None):
    checks = {'result.actor.form': 20, 'result.truncated': False}
    if selection is None:
        selection = {'nodes': NODES}
        checks['result.geometry.status'] = 'inventory'
    request = dict(targetFormId=20, selection=selection)
    args = dict(extension='autotest.geometry', version=GEOMETRY_VERSION, operation='sample', request=request)
    row = step(name, 'test-extension', args, checks, timeout=20)
    row['assert'].append({'path': 'result.actor.runtimeHandle', 'min': 1})
    return row


def driver_ok(name):
    return step(name, 'driver', {'action': 'status'}, {
        'acknowledgedByDriver': True, 'protocolVersion': 2, 'rolesUpdated': 7, 'errorRoles': 0, 'expired': False,
    }, poll=True, timeout=8)


def tracked(name):
    return step(name, 'input', {'action': 'observe', 'device': 'vrTrackedSet'},
                {f'frame.{device}.valid': True for device in ('hmd', 'left', 'right')})


def gaze(angle, seq, turn=None, *, label=None, spread=.3):
    def device(x, y, z, pitch=0, yaw=0):
        c, s = cos(radians(pitch)), sin(radians(pitch))
        a, b = cos(radians(yaw)), sin(radians(yaw))
        first = [a, -b*s, b*c] if yaw else [1, 0, 0]
        last = [-b, -a*s, a*c] if yaw else [0, -s, c]
        return dict(controller=dict(axes=[[0, 0]] * 5, pressed=0, touched=0),
                    matrix=[*first, x, 0, c, s, y, *last, z])

    label = label or turn or angle
    yaw = LOOKS[turn][1] if turn else 0
    frame = dict(hmd=device(0, 1.65, 0, angle, yaw), left=device(-spread, 1.2, -0.35),
                 right=device(spread, 1.2, -0.35), originCode=1, seq=seq, tMs=0)
    yield step(f'gaze {label}', 'driver', dict(action='publish', frame=frame, holdSeconds=22),
               {'published': True}, timeout=24)
    yield driver_ok(f'ack {label}')


def settings(prefix, view):
    for key, value in zip(('headInFrontDistance', 'headAboveDistance'), view or (10., 13.), strict=True):
        yield call(prefix + key, 'VRIK', 'VrikGetSetting', key, expected=value)


def beast_view_checks(rows, view, *, baseline=False):
    """Read back the coupled settings on a stock calibration without driving VRIK."""
    front, above = view or (10., 13.)
    human = dict(bodySize=1., lockHeightToBody=0., headInFrontDistance=front,
                 headAboveDistance=above, playerHeight=4., vrScale=70.)
    # Papyrus returns a float even though the native VRIK interface uses doubles.
    wolf = dict(human, bodySize=struct.unpack('<f', struct.pack('<f', 1.1))[0], lockHeightToBody=1.,
                headInFrontDistance=max(16., front), headAboveDistance=max(23., above))
    if baseline:
        wolf = human
    phases = {'human-error': human, 'GetBeastWeight': wolf, 'input cleared': human,
              'first active 0': wolf, 'first bank restored': human, 'reloaded status': human}
    for row in rows:
        name = row['name']
        yield row
        expected = phases.get(name)
        if name.endswith('journal mesh during'):
            expected = human
        elif name.endswith('journal mesh after'):
            expected = wolf
        if expected:
            # Take one sample per setting. Polling until the desired value
            # would hide a calibration leak while the menu is already open.
            for key, value in expected.items():
                yield call(f'view {name} {key}', 'VRIK', 'VrikGetSetting', key, expected=value)


def checkpoint(action, checks, timeout):
    request = dict(action=action, scope='owned-disposable-profile', saveTag='claw-nord')
    return step(action, 'platform', dict(operation='input.perform', request=request), checks, timeout=timeout)


def settled(name, minimum):
    row = step(name, 'inspect', {'kind': 'scene'}, {'playerLoaded': True, 'cell.editorId': 'RealmLorkhan'},
               poll=True, guardWorld=True, timeout=100)
    row['assert'].append({'path': 'daysPassed', 'min': minimum})
    return row


def first_cycle(sex):
    channel = INPUTS[sex][3]
    for row in activate(sex):
        yield dict(row, name='first ' + row['name'])
    yield claw('first morph', 'GetOwnMorph', channel)
    yield call('first applied', 'NiOverride', 'GetBodyMorph', PLAYER, channel, OWNER)
    # The initial rig is still settling. Keep reading the native lifecycle
    # while waiting for the same observation window as a normal first hold.
    yield settled('first contact window', .354)
    for i in range(len(DIRECTIONS)):
        yield claw(f'first active {i}', 'GetStatus', expected=2, wait=8)
        yield call(f'first bank {i}', 'CLAWContactReadback', 'Read', 0, 0.2)
    yield call('first timer', 'Quest', 'IsRunning', target=TIMER, expected=True)
    yield call('first Nord', 'Actor', 'GetRace', target=PLAYER, expected=NORD, wait=180)
    yield claw('first back', 'GetStatus', expected=5, wait=30)
    yield call('first cleared', 'NiOverride', 'GetBodyMorph', PLAYER, channel, OWNER, expected=0.0)
    # The normal timer can still be running when the Nord race first returns.
    yield call('first bank restored', 'CLAWContactReadback', 'Read', 0, 3.0)
    yield call('first expiry', 'Quest', 'IsRunning', target=TIMER, expected=False)


def before_reload(sex, timing, vanilla=False):
    """Save a human. No live handle or geometry crosses the load."""
    key = (PLAYER, INPUTS[sex][1], KEY)
    if timing == 'before':
        yield settled('fresh world settled', .3503)
        yield call('fresh human bank', 'CLAWContactReadback', 'Read', 0, 0.2)
    else:
        yield from first_cycle(sex)
    yield checkpoint('save_game', {'save.completed': True, 'save.ownedByAttempt': True,
                                   'save.cell.editorId': 'RealmLorkhan'}, 60)
    yield call('clear checkpoint input', 'NiOverride', 'ClearBodyMorph', *key)
    yield call('checkpoint input absent', 'NiOverride', 'GetBodyMorph', *key, expected=0.0)
    yield checkpoint('load_game', {'lifecycle.worldReady': True, 'lifecycle.pidChanged': False,
                                   'lifecycle.generationChanged': True, 'lifecycle.oldReferenceTagsInvalidated': True,
                                   'lifecycle.destinationCell.editorId': 'RealmLorkhan'}, 120)
    yield from loaded_human(sex, vanilla)


def loaded_human(sex, vanilla=False, *, preinstall=False, contacts=True):
    _, source, value, channel = INPUTS[sex]
    yield call('reloaded race', 'Actor', 'GetRace', target=PLAYER, expected=NORD, wait=30)
    yield claw('reloaded status', 'GetStatus', expected=5, wait=30)
    yield call('checkpoint input returned', 'NiOverride', 'GetBodyMorph', PLAYER, source, KEY,
               expected=0.0 if preinstall else value)
    yield claw('reloaded family', 'GetMorphFamily', expected=human_family(sex, vanilla))
    yield call('reloaded cleared', 'NiOverride', 'GetBodyMorph', PLAYER, channel, OWNER, expected=0.0)
    if contacts:
        yield call('reloaded human bank', 'CLAWContactReadback', 'Read', 0, 1.0)


def new_nord(sex, *, select=False):
    yield step('owned-world-readable', 'inspect', {'kind': 'scene'},
               {'playerLoaded': True, 'cell.editorId': 'RealmLorkhan'}, timeout=8)
    yield driver_ok('driver ready')
    yield tracked('tracked devices')
    yield call('race', 'Actor', 'GetRace', target=PLAYER, expected=NORD)
    if select and sex == 'female':
        actor = dict(reference=PLAYER['form'], base=PLAYER_BASE['form'])
        selection = dict(action='set-sex', actor=actor, sex=sex)
        yield step('select female Nord', 'platform', dict(operation='object.perform', request=selection),
                   {'action.completed': True, 'actor.sex': sex, 'actor.loaded3D': True}, timeout=25)
    yield call('selected sex', 'ActorBase', 'GetSex', target=PLAYER_BASE, expected=int(sex == 'female'))


def before_install(sex):
    """Prepare a new disposable Nord in a profile with all CLAW packages absent."""
    rows = list(move_to_hold(new_nord(sex, select=True), REALM_SPOTS['remote']))
    rows += [settled('fresh world settled', .3503),
             call('before save race', 'Actor', 'GetRace', target=PLAYER, expected=NORD),
             call('before save sex', 'ActorBase', 'GetSex', target=PLAYER_BASE, expected=int(sex == 'female')),
             call('before save alive', 'Actor', 'IsDead', target=PLAYER, expected=False),
             call('before save peaceful', 'Actor', 'IsInCombat', target=PLAYER, expected=False),
             checkpoint('save_game', {'save.completed': True, 'save.ownedByAttempt': True,
                                      'save.cell.editorId': 'RealmLorkhan'}, 60)]
    return dict(name=f'Pre-install {sex} Nord', schemaVersion=1, startMode='new-game',
                cell='RealmLorkhan', requireSaveCustody=True, steps=rows)


def steps(sex, contacts=False, reload=False, *, pinned=False, touch=None, sweep=False, view=None, journal=False,
          move_hands=False, beast_view=False, vanilla=False, camera_samples=False):
    if reload and not contacts and reload != 'preinstall':
        raise ValueError('The checkpoint scenario requires contacts')
    family, source, value, _ = INPUTS[sex]
    key = (PLAYER, source, KEY)
    yield from new_nord(sex)
    if pinned:
        # Read saved or unseeded inputs before the scenario can change them.
        yield from loaded_human(sex, vanilla, preinstall=reload == 'preinstall', contacts=contacts)
    else:
        # On a stock installation the family comes solely from the installer.
        # Only the checkpoint test needs an independent key to prove persistence.
        if not vanilla or reload:
            yield call('input', 'NiOverride', 'SetBodyMorph', *key, value)
            yield call('source', 'NiOverride', 'GetBodyMorph', *key, expected=value)
        if not vanilla:
            yield claw('bind', 'ConfigureMorphFamily', family, expected=True)
            yield claw('bound', 'GetStatus', expected=5, wait=30)
            yield claw('refresh', 'Refresh', expected=True)
        yield claw('human', 'GetStatus', expected=5, wait=30)
        yield claw('family', 'GetMorphFamily', expected=human_family(sex, vanilla))
    yield claw('human-error', 'GetLastError', expected='')
    if not beast_view:
        yield from settings('before ', view)
    if reload and not pinned:
        yield from before_reload(sex, reload, vanilla)
    if move_hands:
        # SteamVR can put a stationary virtual controller into standby during
        # the second transformation. Move only while human, outside all holds.
        for seq, (label, span) in enumerate((('hands out', .45), ('hands back', .3)), 1):
            yield from gaze(0, seq, label=label, spread=span)
            yield call(label + ' Nord', 'Actor', 'GetRace', target=PLAYER, expected=NORD)
            yield tracked(label + ' observed')
    yield geometry('human meshes')
    yield from activate(sex)
    if view and not beast_view:
        yield from settings('active ', view)
    yield from observe(sex, contacts, touch, sweep, view, journal, seq_offset=2 if move_hands else 0,
                       beast_view=beast_view, clear_input=not vanilla or reload in ('before', 'after'),
                       camera_samples=camera_samples)


def activate(sex):
    # A new-game quest can still be starting when the world first becomes readable.
    yield settled('initial world settled', .3503)
    yield call('initializer-stage', 'Quest', 'GetCurrentStageID', target=INITIALIZER, expected=1)
    yield call('initializer-active', 'Quest', 'IsRunning', target=INITIALIZER, expected=True)
    for control in ('IsDead', 'IsInCombat', 'IsOnMount'):
        yield call(control, 'Actor', control, target=PLAYER, expected=False)
    yield call('ordinary-beast-form', 'Spell', 'Cast', PLAYER, None, target={'form': '0x00092C48'})
    yield call('wolf-race', 'Actor', 'GetRace', target=PLAYER, expected=WOLF, wait=66)
    # Default race skin need not appear in inventory as equipped. Inspect the attached 3D separately.
    yield call('wolf-garment', 'Actor', 'IsEquipped', GEAR, target=PLAYER)
    yield call('wolf sex', 'ActorBase', 'GetSex', target=PLAYER_BASE, expected=int(sex == 'female'))
    yield claw('body', 'GetStatus', expected=2, wait=30)
    yield claw('GetLastError', 'GetLastError', expected='')
    for command in ('GetAppliedCoatPattern', 'GetCoatPatternStatus', 'GetHumanWeight', 'GetBeastWeight'):
        yield claw(command, command)


def player_probes(plan):
    positions = wand_positions(plan)
    version = plan.get('observerVersion', '1.0.0')
    yield listener('arm player', 20, version)
    for i, xyz in enumerate([*positions, None]):
        label = f'touch {i}' if xyz else 'release hands'
        frame = wand_frame('right', xyz) if xyz else next(gaze(0, i + 4))['args']['frame']
        frame['seq'] = i + 4
        yield step(label + ' move', 'driver', dict(action='publish', frame=frame, holdSeconds=20),
                   {'published': True}, timeout=16)
        yield driver_ok(label + ' ack')
        yield tracked(label + ' first')
        if xyz:
            if plan.get('sampleAfterMove'):
                yield listener(label + ' transition', 20, version)
            sample = call(label + ' bank', 'CLAWContactReadback', 'Read', 0, 1.65)
            sample['args']['timeoutMs'] = 12000
            yield sample
            yield listener(label + ' report', 20, version)
            yield tracked(label + ' last')


def journal_intervals(journal):
    return (0.3, 0.11, 0.47, 0.22, 0.66, 0.91) if journal == 'stress' else (0.3,)


def journal_cycle(delay=0.3):
    """Exercise the engine's menu culling. Never dismiss an existing dialog."""
    def menus(label, opened=False):
        row = step('journal ' + label, 'menu', {'action': 'list'}, {'messageBoxOpen': False}, timeout=10)
        if opened:
            row['assert'].append({'path': 'openMenus', 'contains': 'Journal Menu'})
        return row

    def change(action):
        return step('journal ' + action, 'menu', {'action': action, 'name': 'Journal Menu'},
                    {}, observe=True, timeout=10)

    def arrived(label, menu):
        # The command just queues a transition. Do not start a latent Papyrus
        # read until the requested menu is the only one on the stack.
        return step('journal ' + label, 'menu', {'action': 'list'},
                    {'messageBoxOpen': False, 'openMenus': [menu]}, poll=True, timeout=5)

    def bank(label, delay):
        sample = call('journal bank ' + label, 'CLAWContactReadback', 'Read', 0, delay)
        # The read itself waits up to 3.8 s plus a bounded busy interval.
        # Give the VM the same dispatch budget as a held-wand observation.
        sample['args']['timeoutMs'] = 12000
        return sample

    yield bank('before', delay)
    yield geometry('journal mesh before')
    yield call('journal absent', 'UI', 'IsMenuOpen', 'Journal Menu', expected=False)
    yield menus('before')
    yield change('open')
    yield arrived('entered', 'Journal Menu')
    yield bank('during', 2.0)
    yield menus('during', True)
    yield geometry('journal mesh during')
    yield menus('pre-close', True)
    yield change('close')
    yield arrived('returned', 'HUD Menu')
    yield bank('after', 3.8)
    yield menus('after')
    yield call('journal closed', 'UI', 'IsMenuOpen', 'Journal Menu', expected=False)
    yield geometry('journal mesh after')


def observe(sex, contacts, touch=None, sweep=False, view=None, journal=False, *, seq_offset=0, beast_view=False,
            clear_input=True, camera_samples=False):
    _, source, _, channel = INPUTS[sex]
    key = (PLAYER, source, KEY)
    for index, (direction, angle, count) in enumerate(directions(sweep, camera_samples)):
        if index:
            yield from gaze(angle, index + seq_offset, direction if direction in LOOKS else None)
        for i in range(count):
            yield geometry(f'{direction}-{i}')
            yield tracked(f'{direction}-devices-{i}')
        if journal and index == 0:
            for cycle, delay in enumerate(journal_intervals(journal), 1):
                for row in journal_cycle(delay):
                    if journal == 'save-vrik' and row['name'] == 'journal pre-close':
                        yield call('journal save VRIK', 'VRIK', 'VrikSaveSettings')
                    if cycle > 1:
                        row['name'] = f"{cycle} {row['name']}"
                    yield row
        if contacts and direction not in LOOKS:
            yield call(f'contacts {direction}', 'CLAWContactReadback', 'Read', 0, 0.2)
        if index == 0:
            yield call('timer-running', 'Quest', 'IsRunning', target=TIMER, expected=True)
            for name, output in [('morph', channel), ('torso', 'CLAWTorsoGirth')]:
                yield claw(name, 'GetOwnMorph', output)
                yield call(name + ' applied', 'NiOverride', 'GetBodyMorph', PLAYER, output, OWNER)
    # The engine interns the body name in upper case on this fixture.
    for name, indices in PROBES.items():
        engine_name = 'BODY' if name == 'body' else name
        yield geometry('mesh ' + name, dict(name=engine_name, topology=True, indices=indices))

    if touch is not None:
        yield from player_probes(touch)
    yield call('timer confirmed', 'Quest', 'IsRunning', target=TIMER, expected=True)
    yield call('Nord restored', 'Actor', 'GetRace', target=PLAYER, expected=NORD, wait=180)
    yield call('wolf-garment-off', 'Actor', 'IsEquipped', GEAR, target=PLAYER, expected=False)
    yield claw('back', 'GetStatus', expected=5, wait=30)
    for name, output in [('morph', channel), ('torso', 'CLAWTorsoGirth')]:
        yield call('post ' + name, 'NiOverride', 'GetBodyMorph', PLAYER, output, OWNER, expected=0.0)
    # The race and morph keys may already be human while the wolf mesh is still attached.
    # Keep the transition observable, including any late reappearance of the wolf.
    for i in range(RETURN_SAMPLES):
        yield geometry(f'return-{i}')
        yield call(f'return timer-{i}', 'Quest', 'IsRunning', target=TIMER)
    yield call('final race', 'Actor', 'GetRace', target=PLAYER, expected=NORD)
    if contacts:
        yield call('contacts restored', 'CLAWContactReadback', 'Read', 0, 0.2)
    yield claw('final status', 'GetStatus', expected=5)
    yield call('final morph', 'NiOverride', 'GetBodyMorph', PLAYER, channel, OWNER, expected=0.0)
    yield claw('after-return-error', 'GetLastError', expected='')
    if clear_input:
        yield call('remove input', 'NiOverride', 'ClearBodyMorph', *key)
    yield call('input cleared', 'NiOverride', 'GetBodyMorph', *key, expected=0.0)
    if not beast_view:
        yield from settings('after ', view)


def with_player_checks(rows):
    """Sample the player between holds without moving the hands or altering combat."""
    for row in rows:
        name = row['name']
        if (name.endswith('ordinary-beast-form') or name.startswith(('contacts ', 'first bank ', 'gaze '))
                or name in ('arm player', 'timer confirmed', 'first timer', 'final race')):
            prefix = 'guard ' + name + ' '
            yield step(prefix + 'world', 'inspect', {'kind': 'scene'},
                       {'playerLoaded': True, 'cell.editorId': 'RealmLorkhan'},
                       timeout=8, poll=True, guardWorld=True)
            health = call(prefix + 'health', 'Actor', 'GetActorValue', 'Health', target=PLAYER)
            health['assert'].append({'path': 'returned', 'min': 0.001})
            yield health
            for check in ('IsDead', 'IsInCombat'):
                yield call(prefix + check, 'Actor', check, target=PLAYER, expected=False)
        yield row


def probe_armor(rows):
    for row in rows:
        yield row
        if row['name'] in ('human meshes', f'return-{RETURN_SAMPLES - 1}'):
            yield geometry('armor ' + row['name'], dict(name=HIMBO_ARMOR, topology=True, indices=list(HIMBO_POINTS)))


# Stationary Realm of Lorkhan location from the physical headset control.
REALM_SPOTS = {
    'headset': (6065.2177734375, -19885.96484375, 4976.025390625),
    # XY near the center of a walkable triangle in Realm's 020109 navmesh.
    # Z is the player's observed landing height on the actual collision mesh.
    'remote': (3867.86, -14839.54, 4626.708),
}


def move_to_hold(rows, position):
    """One move in the owned new world. Check landing and retain all combat guards."""
    for row in rows:
        yield row
        if row['name'] == 'selected sex':
            yield call('realm position', 'ObjectReference', 'SetPosition', *position, target=PLAYER)
            for axis, value in zip('XYZ', position, strict=True):
                read = call('landing ' + axis, 'ObjectReference', 'GetPosition' + axis, target=PLAYER)
                read['assert'].extend([{'path': 'returned', 'min': value - 3},
                                       {'path': 'returned', 'max': value + 3}])
                yield read


CHEST_SIZES = {'male': {'body_CLAWChest': 1310, 'ChestBlend': 698, 'fur_chest': 360},
               'female': {'body_CLAWChest': 2166, 'ChestBlend': 1410, 'fur_chest': 492}}
CHEST_NODES = ['NPC Spine [Spn0]', 'NPC Spine1 [Spn1]', 'NPC R Clavicle [RClv]', 'NPC L Clavicle [RClv]',
               'NPC L UpperArm [RUar]', 'NPC R UpperArm [RUar]', 'NPC L UpperarmTwist1 [LUt1]',
               'NPC L UpperarmTwist2 [LUt2]', 'NPC R UpperarmTwist1 [RUt1]', 'NPC R UpperarmTwist2 [RUt2]']


def chest_chunks(sex):
    for shape, count in CHEST_SIZES[sex].items():
        for start in range(0, count, 128):
            yield shape, list(range(start, min(start + 128, count)))


def chest_stream(sex, phase):
    for shape, ids in chest_chunks(sex):
        name = f'chest {phase} {shape} {ids[0]}'
        if ids[0] % 512 == 0:
            yield step(name + ' world', 'inspect', {'kind': 'scene'},
                       {'playerLoaded': True, 'cell.editorId': 'RealmLorkhan'},
                       timeout=8, poll=True, guardWorld=True)
        yield geometry(name, dict(name=shape, topology=True, indices=ids))


P1_NODES = ['NPC L Breast P1', 'NPC R Breast P1']
P1_CONTEXT = ['CME Spine2 [Spn2]', 'Breast P1', 'NPC L PreBreast P1', 'NPC R PreBreast P1',
              'NPC L Breast01 P1', 'NPC R Breast01 P1', 'Breast', 'NPC L Breast', 'NPC R Breast',
              'Breast P2', 'Breast P3']


def bracket_camera(rows, sweep, chest_sex=None, chest_ancestry=False):
    """Read the native camera on either side of one Geometry inventory."""
    holds = {f'{pose}-{i}' for pose, _, _ in directions(sweep) for i in CAMERA_SAMPLES}
    holds.update(('human meshes', f'return-{RETURN_SAMPLES - 1}'))
    for row in rows:
        name = row['name']
        if chest_sex and name == 'forward-6':
            yield from chest_stream(chest_sex, 'start')
        if chest_sex and name == 'mesh body':
            yield from chest_stream(chest_sex, 'end')
        if chest_ancestry:
            selection = row['args'].get('request', {}).get('selection', {})
            if 'nodes' in selection:
                selection['nodes'] = NODES + CHEST_NODES + P1_NODES + P1_CONTEXT
        if name in holds:
            if chest_sex and not chest_ancestry and name not in ('human meshes', f'return-{RETURN_SAMPLES - 1}'):
                extra = P1_NODES if chest_sex == 'female' else []
                row['args']['request']['selection']['nodes'] = NODES + CHEST_NODES + extra
            yield call('heading ' + name, 'ObjectReference', 'GetAngleZ', target=PLAYER)
            yield step('camera before ' + name, 'camera', {'action': 'get'}, {}, observe=True, timeout=8)
        yield row
        if name in holds:
            yield step('camera after ' + name, 'camera', {'action': 'get'}, {}, observe=True, timeout=8)


REGISTRATION_SAMPLES = 12


def read_registration(rows):
    """Keep every reply at fixed intervals, independent of the status returned."""
    for row in rows:
        if row['name'] == 'forward-0':
            for i in range(REGISTRATION_SAMPLES):
                # Each Papyrus call waits a second. Drain the bounded lifecycle stream
                # between calls even in a busy world, without repeating a readback.
                yield step(f'registration world {i}', 'inspect', {'kind': 'scene'},
                           {'playerLoaded': True, 'cell.editorId': 'RealmLorkhan'},
                           timeout=8, poll=True, guardWorld=True)
                yield call(f'registration {i}', 'CLAWContactReadback', 'Read', 0, 1.0)
        yield row


def scenario(sex, contacts=False, reload=False, fixture=None, *, touch=None, sweep=False, view=None, beast_view=False,
             guard_player=False, himbo_armor=False, journal=False, move_hands=False, vanilla=False,
             realm_spot=None, camera_samples=False, registration=False, chest_ancestry=False):
    if chest_ancestry and (sex != 'female' or camera_samples != 'chest'):
        raise ValueError('Chest ancestry requires a female chest sweep')
    name = f'CLAW VR {sex} timed Beast Form' + (' with contact reload' if reload and contacts else '')
    start = {'startMode': 'new-game'}
    preinstall = reload == 'preinstall'
    if preinstall and (fixture is None or not vanilla or not guard_player):
        raise ValueError('Expected a guarded pre-install human fixture and vanilla body')
    if fixture is not None:
        if (reload not in ('before', 'after', 'preinstall') or not isinstance(fixture, dict)
                or set(fixture) != {'saveStem', 'essSha256', 'skseSha256'}
                or not all(isinstance(v, str) for v in fixture.values())
                or not re.fullmatch('[a-zA-Z0-9_-]+', fixture['saveStem'])
                or not all(re.fullmatch('[a-f0-9]{64}', fixture[k+'Sha256']) for k in ('ess', 'skse'))):
            raise ValueError('Expected a pinned human save and its original transformation stage')
        start = {'fixture': fixture}
        name += ' from pre-install save' if preinstall else ' from ' + reload + ' the first transformation'
    if touch is not None:
        # A pinned save starts its own process. A mid-run load would mix
        # observations from two worlds in the controller test.
        if not contacts or (reload and fixture is None):
            raise ValueError('A player reach needs one contacts world')
        name = (name if fixture else 'CLAW VR player') + ' | held right wand | contacts'
        if isinstance(touch, dict) and 'receiver' in touch:
            name += ' | ' + str(touch['receiver'])
    if sweep:
        if (reload and not preinstall) or touch is not None:
            raise ValueError('A directional sweep needs its own timed transformation')
        name += ' | directional sweep'
    if view is not None:
        if not sweep or len(view) != 2 or not all(isfinite(x) for x in view):
            raise ValueError('Expected two finite VRIK distances on a sweep')
        name += f' | VRIK {view[0]:g}/{view[1]:g}'
    if journal and (not contacts or ((reload or fixture is not None) and not preinstall) or sweep):
        raise ValueError('The Journal test requires a fresh, stationary contacts scene')
    if journal == 'stress' and touch is not None:
        raise ValueError('Run timed hand holds separately from repeated menu cycles')
    if journal == 'save-vrik':
        if beast_view is not True or not guard_player or touch is not None:
            raise ValueError('VRIK save needs one guarded reversible view test')
        name += ' | save VRIK during Journal'
    if move_hands:
        if reload != 'after' or fixture is not None:
            raise ValueError('Hand movement requires a same-process load after the first transformation')
        name += ' | hand movement after load'
    if vanilla:
        if himbo_armor:
            raise ValueError('Choose one human body')
        name += ' | vanilla'
    rows = steps(sex, contacts, reload, pinned=fixture is not None, touch=touch, sweep=sweep, view=view,
                 journal=journal, move_hands=move_hands, beast_view=beast_view, vanilla=vanilla,
                 camera_samples=camera_samples)
    if realm_spot:
        if not guard_player or fixture is not None or realm_spot not in REALM_SPOTS:
            raise ValueError('A Realm position requires a guarded new game')
        name += f' | {realm_spot} position'
        rows = move_to_hold(rows, REALM_SPOTS[realm_spot])
    if camera_samples:
        chest = camera_samples == 'chest'
        if chest and not sweep:
            raise ValueError('Chest replay requires a directional sweep')
        name += ' | camera and chest' if chest else ' | camera samples'
        if chest_ancestry:
            name += ' | P1 ancestry'
        rows = bracket_camera(rows, sweep, sex if chest else None, chest_ancestry)
    if registration:
        if not contacts:
            raise ValueError('Registration measurements require Contacts')
        name += ' | initial contacts'
        rows = read_registration(rows)
    if beast_view:
        baseline = beast_view == 'baseline'
        name += ' | unchanged view control' if baseline else ' | reversible beast view'
        rows = beast_view_checks(rows, view, baseline=baseline)
    if guard_player:
        name += ' | player checks'
        rows = with_player_checks(rows)
    if himbo_armor:
        if sex != 'male':
            raise ValueError('The HIMBO armor fixture requires a male player')
        name += ' | HIMBO armor'
        rows = probe_armor(rows)
    return dict(name=name, schemaVersion=1, **start, cell='RealmLorkhan', requireSaveCustody=True,
                steps=list(rows))


def reload_option(parser):
    parser.add_argument('--registration', action='store_true', help='Read the first twelve player contact states')
    parser.add_argument('--chest-ancestry', action='store_true',
                        help='Include P1 parents and nearby branches in every inventory of a female chest sweep')
    camera = parser.add_mutually_exclusive_group()
    camera.add_argument('--camera-samples', action='store_true', help='Bracket held poses with read-only camera samples')
    camera.add_argument('--camera-chest', dest='camera_samples', action='store_const', const='chest',
                        help='Read three attached chest shapes before and after a pitch sweep')
    parser.add_argument('--realm-spot', choices=REALM_SPOTS, help='Move the new character to a known position in Realm')
    parser.add_argument('--vanilla', action='store_true', help='Check the default game-weight family without rebinding it')
    def load_pin(path):
        pin = json.loads(Path(path).read_bytes())
        if not isinstance(pin, dict):
            raise argparse.ArgumentTypeError('Expected a JSON object')
        return pin

    parser.add_argument('--reload', nargs='?', choices=('before', 'after', 'preinstall'), const='after',
                        help='Load a human before or after Beast Form, or from a pre-install save with --fixture')
    parser.add_argument('--fixture', type=load_pin,
                        help='Start from an earlier owned ESS/SKSE pin instead of creating a new save')
    parser.add_argument('--move-hands', action='store_true',
                        help='Move and return both virtual hands once as a human with --reload after')
    parser.add_argument('--touch-plan', type=load_pin,
                        help='Stationary right hand plan for a new game or a pinned human save in a new process')
    parser.add_argument('--sweep', action='store_true', help='Check additional pitch and yaw angles')
    parser.add_argument('--guard-player', action='store_true',
                        help='Check the cell, health and combat state between holds')
    menu = parser.add_mutually_exclusive_group()
    menu.add_argument('--journal', action='store_true',
                      help='Check contact recovery after closing the Journal in Beast Form')
    menu.add_argument('--journal-stress', dest='journal', action='store_const', const='stress',
                      help='Repeat the Journal check at six offsets within one transformation')
    menu.add_argument('--journal-save-vrik', dest='journal', action='store_const', const='save-vrik',
                      help='Call VrikSaveSettings once. Use an isolated VRIK package with INI backup and collection')
    parser.add_argument('--himbo-armor', action='store_true',
                        help='Probe the pinned male Nord body by its generated armor name and topology')
    parser.add_argument('--expect-view', type=float, nargs=2, metavar=('FRONT', 'ABOVE'),
                        help='Verify the isolated VRIK profile before, during and after transformation')
    calibration = parser.add_mutually_exclusive_group()
    calibration.add_argument('--beast-view', action='store_true',
                             help='Check temporary VRIK fit and restoration. --expect-view sets human distances')
    calibration.add_argument('--baseline-view', dest='beast_view', action='store_const', const='baseline',
                             help='Run the same reads on the original build with unchanged calibration')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sex', choices=INPUTS)
    parser.add_argument('output', type=Path)
    parser.add_argument('--contacts', action='store_true', help='Read the optional VR ledger using the test PEX')
    parser.add_argument('--prepare-nord', action='store_true',
                        help='Save a new Nord before installing CLAW. Requires an isolated profile without CLAW')
    reload_option(parser)
    args = parser.parse_args()
    if args.prepare_nord and any(value != parser.get_default(key) for key, value in vars(args).items()
                                 if key not in ('sex', 'output', 'prepare_nord')):
        parser.error('--prepare-nord only accepts the sex and the output path')
    spec = before_install(args.sex) if args.prepare_nord else scenario(
                    args.sex, args.contacts, args.reload, args.fixture, touch=args.touch_plan,
                    sweep=args.sweep, view=args.expect_view, beast_view=args.beast_view, guard_player=args.guard_player,
                    himbo_armor=args.himbo_armor, journal=args.journal, move_hands=args.move_hands, vanilla=args.vanilla,
                    realm_spot=args.realm_spot, camera_samples=args.camera_samples, registration=args.registration,
                    chest_ancestry=args.chest_ancestry)
    with args.output.open('x', encoding='utf8', newline='\n') as dest:
        json.dump(spec, dest, indent=2)
        dest.write('\n')
