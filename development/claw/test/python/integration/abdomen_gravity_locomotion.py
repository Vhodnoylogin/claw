"""Verify stock FSMP abdomen responses during actual third-person SE movement."""

from contextlib import ExitStack
import json
import math
from pathlib import Path
import re
from statistics import median
import time

from abdomen_gravity_scene import CONTROL, MORPH, PARENT, SUBJECTS
from breast_attachment_world import observe, request
from breast_gravity_motion import PLAYER_BASE
from coat_regional_scene import CELL, FLOOR_Z, PLAYER, WALL_X, WOLF_RACE, require
from fsmp_probe import relative
from publicity_release_comparisons import verify_nevernude
from publicity_se_scene import PublicityScene


TEST_KEY = 'CLAW.AbdomenLocomotionProbe'
ACTOR = {'form': PLAYER}
ROLE = 'owned-player'
START = (WALL_X + 115., 1536., FLOOR_Z)
CALF = 'NPC L Calf [LClf]'
BEAST_POWER, BEAST_SKIN, BEAST_ADDON = '0x00092C48', '0x000CDD86', '0x000CDD87'
BEAST_QUEST, BEAST_INIT, BEAST_TIMER, CLOCK = '0x0002BA16', '0x0004B2D9', '0x0002BA19', '0x00000039'
STARTUP_EFFECTS = ('0x00092C45', '0x000F8209')
DRIVER_ALIAS = re.compile(rb'Rename Bone CLAW Belly Motion -> '
                          rb'(hdtSSEPhysics_AutoRename_Armor_[0-9A-F]{8} CLAW Belly Motion)\.')


def moving_rows(rows):
    moving = []
    for previous, current in zip(rows, rows[1:]):
        elapsed = (current['time'] - previous['time']) / 1e9
        require(elapsed > 0, 'Nonmonotonic gait sample')
        speed = math.dist(previous['position'][:2], current['position'][:2]) / elapsed
        if 20. <= speed <= 550.:
            moving.append({**current, 'speedGUPerSecond': speed})
    return moving


def lane_stats(lane, gait):
    lower, upper = (35., 155.) if gait == 'walk' else (270., 550.)
    moving = [row for row in lane['moving'] if lower <= row['speedGUPerSecond'] <= upper]
    require(len(moving) >= 6 and lane['netTravelGU'] >= 25., 'Insufficient observed ' + gait)
    stride = max(row['calfLocalY'] for row in moving) - min(row['calfLocalY'] for row in moving)
    require(stride >= 3., 'Insufficient leg animation in ' + gait)
    return {'speed': median(row['speedGUPerSecond'] for row in moving), 'restResidualWorldZ':
            median(row['restResidualZ'] for row in moving), 'frames': len(moving), 'calfLocalYRangeGU': stride}


def compare(control, gravity, *, sexes=('male', 'female')):
    scores = {}
    for sex in sexes:
        scores[sex] = {}
        for action, gait in (('unmodified', 'run'), ('modified', 'walk')):
            a, b = (run['abdomenLocomotion'][sex][action] for run in (control, gravity))
            require(all(row.get('sprinting') is False and row.get('camera') in (8, 9)
                        and row.get('running') is (gait == 'run') for row in (a, b)),
                    'Expected a nonsprinting third-person gait')
            control_stats, gravity_stats = lane_stats(a, gait), lane_stats(b, gait)
            scores[sex][gait] = {'control': control_stats, 'gravity': gravity_stats,
                                 'downGU': control_stats['restResidualWorldZ'] - gravity_stats['restResidualWorldZ']}
    return scores


class AbdomenGravityLocomotion(PublicityScene):
    def __init__(self, session, appearance, rest_offset, mode, *, beast_form=True, sexes=('male',)):
        super().__init__(session, appearance, subjects=(SUBJECTS['male'][0],))
        require(mode in ('control', 'gravity'), 'Unknown pre-staged FSMP configuration')
        require(sexes and len(set(sexes)) == len(sexes) and set(sexes).issubset(SUBJECTS), 'Unknown actor sex lane')
        require(not beast_form or len(sexes) == 1, 'Use one ordinary Beast Form cast per disposable save')
        self.rest_offset = rest_offset
        self.log = Path(session.state['configuration']['skse_logs']) / 'hdtsmp64.log'
        self.data['abdomenLocomotion'] = {}
        self.data['abdomenMode'] = mode
        self.data['beastForm'] = beast_form
        self.beast_form = beast_form
        self.sexes = sexes
        self.input_owner = 'autotest-' + session.state['id']

    def actor(self, function, args, kind, *, write=False):
        return self.papyrus('Actor', function, args, kind, PLAYER, write=write)

    def claw_player(self, function, kind, *args, write=False):
        return self.papyrus('CLAWDistributionNative', function, [ACTOR, *args], kind, write=write)

    def race(self):
        return self.actor('GetRace', [], 'race')['formId']

    def sex(self):
        return self.papyrus('ActorBase', 'GetSex', [], 'int', PLAYER_BASE)

    def set_sex(self, expected):
        if self.sex() != expected:
            command = 'player.sexchange'
            def toggle():
                result = self.tool('console', {'action': 'exec', 'command': command, 'capture': True})
                require(result.get('completed') is True and result.get('queued') is False
                        and result.get('command') == command, 'Player sex change completion is unknown')
            self.mutate('Change the disposable player sex', toggle)
        self.poll(self.sex, lambda sex: sex == expected, 5., 'Disposable player sex did not load')

    def bind_family(self, family):
        require(self.claw_player('ConfigureMorphFamily', 'bool', family, write=True), 'Player family change refused')
        self.poll(lambda: self.claw_player('GetMorphFamily', 'string'), lambda value: value == family, 8.,
                  'Player matrix differs')

    def change_race(self, race):
        self.actor('SetRace', [{'form': race}], 'none', write=True)
        self.poll(self.race, lambda value: value == race, 8., 'Player race did not change')

    def startup_effects(self):
        return any(self.actor('HasMagicEffect', [{'form': effect}], 'bool') for effect in STARTUP_EFFECTS)

    def transform_player(self):
        if not self.beast_form:
            self.change_race(WOLF_RACE)
            return
        self.poll(lambda: (self.papyrus('Quest', 'GetCurrentStageID', [], 'int', BEAST_INIT),
                           self.papyrus('Quest', 'IsRunning', [], 'bool', BEAST_INIT)),
                  lambda value: value == (1, True), 20., 'Beast Form initializer unavailable in the owned save')
        self.papyrus('Spell', 'Cast', [ACTOR, None], 'none', BEAST_POWER, write=True)
        self.poll(lambda: self.race() == WOLF_RACE and not self.startup_effects(), bool, 34.,
                  'Ordinary Beast Form and completed startup effects were not observed')
        self.data.setdefault('vanillaSkinReports', []).append(self.actor('IsEquipped', [{'form': BEAST_SKIN}], 'bool'))

    def verify_human_body(self, sex):
        self.actor('UnequipAll', [], 'none', write=True)
        require(self.claw_player('RequestCoatSurfaceAudit', 'bool'), 'Human body audit was refused')
        chunks = self.poll(lambda: self.claw_player('GetCoatSurfaceAuditChunks', 'string[]'), bool, 6.,
                           'Human body audit unavailable')
        audit = json.loads(''.join(chunks))
        self.data.setdefault('humanCoverage', {})[sex] = audit
        self.save()
        verify_nevernude(audit, sex, PLAYER)

    def become_human(self, original_race):
        if not self.beast_form:
            self.change_race(original_race)
            return
        def tutorial_open():
            return 'Tutorial Menu' in self.tool('menu', {'action': 'list'})['openMenus']

        if tutorial_open():
            self.mutate('Dismiss the owned Beast Form tutorial', lambda: self.tool(
                'menu', {'action': 'close', 'name': 'Tutorial Menu'}))
            self.poll(tutorial_open, lambda opened: not opened, 5., 'Beast Form tutorial did not close')
        require(self.papyrus('Quest', 'IsRunning', [], 'bool', BEAST_QUEST), 'Beast Form timer quest inactive')
        clock = self.papyrus('GlobalVariable', 'GetValue', [], 'float', CLOCK)
        expiry = self.papyrus('GlobalVariable', 'GetValue', [], 'float', BEAST_TIMER)
        require(math.isfinite(clock) and math.isfinite(expiry), 'Invalid vanilla timer')
        if expiry > clock:
            self.papyrus('GlobalVariable', 'SetValue', [clock], 'none', BEAST_TIMER, write=True)
        self.poll(lambda: self.race() == original_race and not self.startup_effects()
                  and self.actor('IsEquipped', [{'form': BEAST_SKIN}], 'bool') is False,
                  bool, 85., 'Vanilla Beast Form did not return and release the wolf skin')

    def find_driver(self, offset):
        # Require an actual solver constraint and bind it to the current owned actor observation.
        candidates = set()
        if self.log.is_file():
            with self.log.open('rb') as stream:
                stream.seek(offset)
                lines = stream.read(2 * 1024 * 1024)
            for name in DRIVER_ALIAS.findall(lines):
                if b'OK: constraint between object ' + PARENT.encode('ascii') + b' <-> ' + name in lines:
                    candidates.add(name.decode('ascii'))
        if not candidates:
            return None
        require(len(candidates) <= 16, 'Too many newly reported FSMP aliases')
        raw = self.tool('inspect', request(PLAYER, tuple(sorted(candidates)), (MORPH,), actor_role=ROLE))
        visible = [row['name'] for row in raw.get('nodes', ()) if row['status'] == 'available']
        require(len(visible) <= 1, 'Several abdomen drivers are visible on the player')
        return visible[0] if visible else None

    def key(self, name, down):
        args = {'device': 'keyboard', 'action': 'down' if down else 'up', 'key': name, 'owner': self.input_owner}
        if down:
            args['maxHoldMs'] = 3600
        result = self.tool('input', args)
        require(result.get('accepted' if down else 'released') is True, f'Keyboard {name} {args["action"]} refused')
        return result

    def lane(self, result, driver, sex, weight, walk_modifier):
        names = PARENT, driver, CALF
        packet = request(PLAYER, names, (MORPH,), actor_role=ROLE)
        self.pose(PLAYER, START, 90.)
        time.sleep(1.1)
        result.update(driver=driver, frames=[], rows=[], inputs=[])

        def sample(last):
            raw = self.tool('inspect', packet)
            result['frames'].append(raw)
            pose = observe(raw, PLAYER, PLAYER_BASE, names, (MORPH,), weight=weight, actor_role=ROLE, sex=sex)
            require(raw['refs'][0]['cellForm'] == CELL and abs(1. - pose['morphs'][MORPH]) < 1e-5,
                    'Player left the scene or lost the abdomen morph')
            if last is not None:
                require(pose['guard'] == last['guard'] and pose['sample'] > last['sample'],
                        'Player model or observation continuity changed')
            parent, helper, calf = (pose['nodes'][name]['world'] for name in names)
            parent_local = relative(helper, parent)['translation']
            rest_z = parent['translation'][2] + parent['scale'] * sum(
                a * b for a, b in zip(parent['rotationRowMajor'][6:9], self.rest_offset, strict=True))
            result['rows'].append({'position': raw['refs'][0]['position'], 'time': pose['time'],
                                   'restResidualZ': helper['translation'][2] - rest_z,
                                   'parentLocal': parent_local, 'calfLocalY': relative(calf, pose['root'])['translation'][1]})
            return pose

        initial = sample(None)
        for _ in range(9):
            time.sleep(.10)
            initial = sample(initial)
        result['standingRestResidualWorldZ'] = [row['restResidualZ'] for row in result['rows']]
        keys = ('leftShift', 'W') if walk_modifier else ('W',)
        try:
            with ExitStack() as controls:
                for key in keys:
                    controls.callback(lambda key=key: result['inputs'].append(self.key(key, False)))
                    result['inputs'].append(self.key(key, True))
                last = initial
                start = time.monotonic()
                end = start + 2.45
                while time.monotonic() < end:
                    last = sample(last)
                    if 'sprinting' not in result and time.monotonic() - start >= 1.46:
                        result['running'] = self.actor('IsRunning', [], 'bool')
                        result['sprinting'] = self.actor('IsSprinting', [], 'bool')
                        result['camera'] = self.papyrus('Game', 'GetCameraState', [], 'int')
                    if math.dist(result['rows'][0]['position'][:2], result['rows'][-1]['position'][:2]) > 490.:
                        break
                    time.sleep(.025)
        finally:
            self.save()
        result['moving'] = moving_rows(result['rows'])
        result['netTravelGU'] = max(math.dist(result['rows'][0]['position'][:2], row['position'][:2])
                                    for row in result['rows'])
        self.save()

    def run(self):
        require(not self.session.state['configuration'].get('reuse_test_profile')
                and self.tool('inspect', {'kind': 'scene'})['cell']['formId'] == CELL,
                'Player trial requires a disposable QASmoke session')
        original_race, original_sex = self.race(), self.sex()
        original_family = self.claw_player('GetMorphFamily', 'string')
        require(original_race != WOLF_RACE and original_sex in (0, 1), 'Unexpected source player')
        self.set_camera(action='freecam', on=False)
        try:
            for name in self.sexes:
                sex = int(name == 'female')
                self.session.phase(f'Prepare and verify {name} walk and run', 155)
                self.set_sex(sex)
                weight = self.papyrus('ActorBase', 'GetWeight', [], 'float', PLAYER_BASE)
                self.bind_family(SUBJECTS[name][1])
                require(self.claw_player('Refresh', 'bool', write=True), 'Human source refresh refused')
                self.poll(lambda: self.claw_player('GetStatus', 'int'), lambda s: s == 5, 8., 'Human source unavailable')
                if self.beast_form:
                    self.verify_human_body(name)
                offset = self.log.stat().st_size if self.log.is_file() else 0
                self.transform_player()
                self.papyrus('Game', 'ForceThirdPerson', [], 'none', write=True)
                self.poll(lambda: self.claw_player('GetStatus', 'int'), lambda s: s == 2, 10., 'CLAW body inactive')
                require(self.papyrus('NiOverride', 'HasBodyMorph', [ACTOR, MORPH, TEST_KEY], 'bool') is False,
                        'Disposable morph key already present')
                self.papyrus('NiOverride', 'SetBodyMorph', [ACTOR, MORPH, TEST_KEY, 1.], 'none', write=True)
                self.papyrus('NiOverride', 'UpdateModelWeight', [ACTOR], 'none', write=True)
                measurements = self.data['abdomenLocomotion'][name] = {}
                route = self.papyrus('DynamicHDT', 'QueryCurrentPhysicsFile',
                                     [ACTOR, {'form': BEAST_ADDON}, False], 'string')
                self.data.setdefault('fsmpBindings', {})[name] = route
                if self.beast_form:
                    # The race's default skin is not necessarily an equipped inventory item.
                    # Capture the provider's actual actor and armor names if its ARMA search misses.
                    require(not route or route.replace('\\', '/').casefold() == CONTROL.casefold(),
                            'Ordinary Beast Form reported a different FSMP XML')
                    if not route:
                        self.data.setdefault('fsmpDetail', {})[name] = self.tool(
                            'console', {'action': 'exec', 'command': 'smp detail', 'capture': True})
                    self.save()
                driver = self.poll(lambda: self.find_driver(offset), bool, 7., 'Player abdomen constraint or driver unavailable')
                for action, modified in (('unmodified', False), ('modified', True)):
                    self.lane(measurements.setdefault(action, {}), driver, sex, weight, modified)
                self.papyrus('NiOverride', 'ClearBodyMorph', [ACTOR, MORPH, TEST_KEY], 'none', write=True)
                self.become_human(original_race)
                self.save()
        finally:
            if not self.data['unknownMutation']:
                self.papyrus('NiOverride', 'ClearBodyMorph', [ACTOR, MORPH, TEST_KEY], 'none', write=True)
                if self.race() != original_race:
                    self.become_human(original_race)
                self.set_sex(original_sex)
                self.bind_family(original_family)
                self.pose(PLAYER, self.camera, 270.)

        self.data['status'] = 'ABDOMEN_LOCOMOTION_SAMPLES_COMPLETE'
        self.save()
        return self.data
