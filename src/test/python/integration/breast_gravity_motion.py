"""Sample ordinary third-person player movement in the disposable SE trial."""

import math
import time

from breast_attachment_world import observe, request
from breast_gravity_scene import BreastGravityScene, MORPH, NODES
from coat_regional_scene import CELL, FLOOR_Z, PLAYER, WALL_X, WOLF_RACE, require


PLAYER_BASE = '0x00000007'
TEST_KEY = 'CLAW.BreastMotionProbe'


def movement_samples(rows, times):
    positions = [row['refs'][0]['position'][:2] for row in rows]
    moving = []
    for index, (before, after) in enumerate(zip(positions[:-1], positions[1:], strict=True)):
        elapsed = (times[index + 1] - times[index]) / 1e9
        require(elapsed > 0, 'Nonmonotonic locomotion timestamps')
        step = math.dist(before, after)
        if step > 1. and 5. <= step / elapsed <= 500.:
            moving.append(index)
    travel = max(math.dist(positions[0], here) for here in positions)
    return moving, travel


class BreastGravityMotion(BreastGravityScene):
    def photograph_morphs(self, case):
        self.sample_player()

    def sample_player(self):
        self.session.phase('Verify and sample the moving female player on a disposable SE profile', 85)
        require(not self.session.state['configuration'].get('reuse_test_profile')
                and self.tool('inspect', {'kind': 'scene'})['cell']['formId'] == CELL,
                'Player trial requires the disposable QASmoke scene')
        original_race = self.papyrus('Actor', 'GetRace', [], 'race', PLAYER)['formId']
        original_sex = self.papyrus('ActorBase', 'GetSex', [], 'int', PLAYER_BASE)
        weight = self.papyrus('ActorBase', 'GetWeight', [], 'float', PLAYER_BASE)
        require(original_race != WOLF_RACE and original_sex == 0 and 0 <= weight <= 100,
                'Unexpected disposable player setup')
        self.set_camera(action='freecam', on=False)
        self.papyrus('Game', 'ForceThirdPerson', [], 'none', write=True)
        wolf = {'form': WOLF_RACE}
        actor = {'form': PLAYER}
        original_family = self.papyrus('CLAWDistributionNative', 'GetMorphFamily', [actor], 'string')
        speed = self.papyrus('Actor', 'GetActorValue', ['SpeedMult'], 'float', PLAYER)
        require(50. <= speed <= 150., 'Unexpected movement multiplier in the disposable profile')

        def bind(family):
            require(self.papyrus('CLAWDistributionNative', 'ConfigureMorphFamily', [actor, family],
                                 'bool', write=True), 'Player family change refused')
            self.poll(lambda: self.papyrus('CLAWDistributionNative', 'GetMorphFamily', [actor], 'string'),
                      lambda value: value == family, 8., 'Player family change is unavailable')

        def sexchange():
            raw = self.tool('console', {'action': 'exec', 'command': 'player.sexchange', 'capture': True})
            require(raw.get('completed') is True and raw.get('queued') is False
                    and raw.get('command') == 'player.sexchange', 'Player sex change could not be confirmed')
            return raw

        self.mutate('Prepare the disposable female player', sexchange)
        require(self.papyrus('ActorBase', 'GetSex', [], 'int', PLAYER_BASE) == 1, 'Female player did not load')
        try:
            bind(self.morph['families']['cbbe']['profile'])
            require(self.papyrus('CLAWDistributionNative', 'Refresh', [actor], 'bool', write=True),
                    'Player human source capture was refused')
            self.poll(lambda: self.papyrus('CLAWDistributionNative', 'GetStatus', [actor], 'int'),
                      lambda value: value == 5, 8., 'Player human profile is unavailable')
            self.papyrus('Actor', 'SetRace', [wolf], 'none', PLAYER, write=True)
            self.poll(lambda: self.papyrus('Actor', 'GetRace', [], 'race', PLAYER)['formId'],
                      lambda value: value == WOLF_RACE, 8., 'Player did not transform')
            self.papyrus('Game', 'ForceThirdPerson', [], 'none', write=True)
            self.poll(lambda: self.papyrus('CLAWDistributionNative', 'GetStatus', [actor], 'int'),
                      lambda value: value == 2, 10., 'Player CLAW body is not active')
            require(self.papyrus('NiOverride', 'HasBodyMorph', [actor, MORPH, TEST_KEY], 'bool') is False,
                    'Locomotion test morph key is already used')
            require(self.papyrus('CLAWDistributionNative', 'GetOwnMorph', [actor, MORPH], 'float') == 0.,
                    'Player breast morph has nonzero CLAW input')
            self.papyrus('Actor', 'ModActorValue', ['SpeedMult', -0.7 * speed], 'none', PLAYER, write=True)
            reduced_speed = self.papyrus('Actor', 'GetActorValue', ['SpeedMult'], 'float', PLAYER)
            require(abs(reduced_speed - 0.3 * speed) < .01, 'Controlled movement multiplier differs')
            self.data['locomotionSubject'] = {'reference': PLAYER, 'base': PLAYER_BASE, 'weight': weight}
            self.data['speedMultiplier'] = reduced_speed
            for stage, _, morph in self.samples:
                self.papyrus('NiOverride', 'SetBodyMorph', [actor, MORPH, TEST_KEY, morph], 'none', write=True)
                self.papyrus('NiOverride', 'UpdateModelWeight', [actor], 'none', write=True)
                self.pose(PLAYER, (WALL_X + 115., 1536., FLOOR_Z), 90.)
                time.sleep(2.4)
                self.walk(stage, morph, weight)
        finally:
            if not self.data['unknownMutation']:
                current_speed = self.papyrus('Actor', 'GetActorValue', ['SpeedMult'], 'float', PLAYER)
                if abs(current_speed - speed) > .01:
                    self.papyrus('Actor', 'ModActorValue', ['SpeedMult', speed - current_speed],
                                 'none', PLAYER, write=True)
                self.papyrus('NiOverride', 'ClearBodyMorph', [actor, MORPH, TEST_KEY], 'none', write=True)
                self.papyrus('Actor', 'SetRace', [{'form': original_race}], 'none', PLAYER, write=True)
                self.poll(lambda: self.papyrus('Actor', 'GetRace', [], 'race', PLAYER)['formId'],
                          lambda value: value == original_race, 8., 'Player did not return to human')
                self.mutate('Restore disposable player sex', sexchange)
                require(self.papyrus('ActorBase', 'GetSex', [], 'int', PLAYER_BASE) == original_sex,
                        'Original disposable player sex could not be verified')
                bind(original_family)
                self.pose(PLAYER, self.camera, 270.)

    def walk(self, stage, morph, weight):
        query = request(PLAYER, NODES, (MORPH,), actor_role="owned-player")
        owner = 'autotest-' + self.session.state['id']

        def sample():
            raw = self.tool('inspect', query)
            pose = observe(raw, PLAYER, PLAYER_BASE, NODES, (MORPH,), weight=weight, actor_role="owned-player")
            require(raw['refs'][0]['cellForm'] == CELL and abs(pose['morphs'][MORPH] - morph) < 1e-5,
                    'Player left the scene or effective morph changed')
            return raw, pose

        before, initial = sample()
        rows, times = [before], [initial['time']]
        last = initial
        down = self.tool('input', {'device': 'keyboard', 'action': 'down', 'key': 'W',
                                   'owner': owner, 'maxHoldMs': 3200})
        try:
            require(down.get('accepted') is True, 'Keyboard movement refused')
            end = time.monotonic() + 2.15
            while time.monotonic() < end:
                raw, pose = sample()
                require(pose['guard'] == last['guard'] and pose['sample'] > last['sample'],
                        'Player, model or sampling continuity changed')
                rows.append(raw)
                times.append(pose['time'])
                last = pose
                time.sleep(.025)
        finally:
            up = self.tool('input', {'device': 'keyboard', 'action': 'up', 'key': 'W', 'owner': owner})
            require(up.get('released') is True, 'Keyboard release not confirmed')
        moving, travel = movement_samples(rows, times)
        self.data.setdefault('locomotion', {})[f'cbbe-{stage}-profile'] = {
            'baseline': before, 'observations': rows[1:], 'movingSamples': moving, 'netTravelGU': travel,
            'motionVerified': len(moving) >= 4 and travel >= 20., 'inputDown': down, 'inputUp': up,
        }
        self.save()
