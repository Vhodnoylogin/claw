"""Select playable HIMBO avatars in one disposable Skyrim VR world."""

from importlib.util import module_from_spec, spec_from_file_location
import json
import math
from pathlib import Path
import re
import time


HERE = Path(__file__).resolve().parent
ROSTER = json.loads((HERE / 'avatars.json').read_bytes())
_spec = spec_from_file_location('claw_avatar_mirror_helpers', HERE.parent / 'player-mirror' / 'run.py')
mirror = module_from_spec(_spec)
_spec.loader.exec_module(mirror)

CLAW = mirror.CLAW
PLAYER = mirror.PLAYER
PLAYER_BASE = mirror.PLAYER_BASE
BEAST = mirror.SCENE['beastRace']
CELL = mirror.SCENE['cell']
TIMER = '0x0002BA19'
DAYS = '0x00000039'
QUEST = '0x0002BA16'
FIXTURE_KEY = 'CLAWTest.VRPlayableAvatar'
SKIN_TINT = 6
WOLF_SKIN = '0x000CDD86'
FORM = mirror.form
form_id = mirror.form_id
require = mirror.require


def command(value):
    """Freeze an operator's command to one of the scene's named actions."""
    require(type(value) is dict and type(value.get('schemaVersion')) is int
            and value['schemaVersion'] == 1, 'Avatar command requires schemaVersion 1')
    action = value.get('action')
    base = {'schemaVersion', 'action', 'requestId'}
    require(action in ('select', 'status', 'finish'), 'Unknown avatar action')
    require(set(value) == (base | {'slot'} if action == 'select' else base),
            'Unexpected avatar command fields')
    require(isinstance(value['requestId'], str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,96}', value['requestId']),
            'Expected one bounded request identity')
    if action == 'select':
        require(isinstance(value['slot'], str) and value['slot'] in ROSTER['slots'],
                'Select light, athletic or dark')
    return value.copy()


def skin_argb(rgb, alpha=255):
    require(type(rgb) in (list, tuple) and len(rgb) == 3 and all(type(v) is int and 0 <= v <= 255 for v in rgb)
            and type(alpha) is int and 0 <= alpha <= 255, 'Invalid ARGB channels')
    value = (alpha << 24) | (rgb[0] << 16) | (rgb[1] << 8) | rgb[2]
    return value if value < 0x80000000 else value - 0x100000000


class AvatarScene:
    """Operate only on the actual player of the already owned copied profile."""

    def __init__(self, session, *, manual=False):
        from skyrim_autotest import actor_domain, native
        from skyrim_autotest.platform import Backend
        from skyrim_autotest.runner import atomic_json

        self.session, self.native, self.domain, self.backend = session, native, actor_domain, Backend
        self.manual = manual
        self.save_json = atomic_json
        state = session.state
        cfg = state['configuration']
        self.game, self.world = state['game'], state['ownedWorldGeneration']
        self.receipt = session.dir / 'claw-vr-playable-avatars.json'
        if manual:
            session.verify_manual()
        else:
            require(cfg.get('game_edition') == 'vr' and cfg.get('reuse_test_profile') is False
                    and cfg.get('allow_owned_save_load') is False and state.get('testProfile')
                    and state.get('testProfileName') == 'Autotest-' + state['id']
                    and state['gameplayBootstrap']['completed'] is True,
                    'Avatar scene requires its own fresh, initialized, disposable TEST VR profile')
        require(not self.receipt.exists(), 'Avatar scene already prepared for this run')
        self.until = time.monotonic() + 20
        self.record = {'schemaVersion': 1, 'run': state['id'], 'game': self.game, 'world': self.world,
                       'pending': None, 'commands': {}, 'activeSlot': None, 'headsetVisualVerified': False}
        self.anchor = self.identity()
        require(self.anchor['actor']['race'] == ROSTER['race'], 'Begin avatar selection as a male Nord')
        self.save()

    def save(self):
        self.save_json(self.receipt, self.record)

    def active(self):
        state = self.session.state
        require(time.monotonic() < self.until and state['ownedWorldGeneration'] == self.world
                and self.native.identity(self.game['pid']) == self.game, 'The exact Skyrim VR session is unavailable')
        if self.manual:
            self.session.verify_manual()
        else:
            require(any(item['role'] == 'game' and item['identity'] == self.game for item in state['owned']),
                    'The runner no longer owns the Skyrim VR process')

    def pap(self, script, function, args, returns, target=None):
        self.active()
        request = {'action': 'call', 'script': script, 'function': function, 'args': args, 'timeoutMs': 5000}
        if target is not None:
            request['self'] = FORM(target)
        accepted = (returns,) if isinstance(returns, str) else returns
        reply = self.session.tool('papyrus', request, timeout=8, deadline=self.until)
        require(reply.get('called') is True and 'returned' in reply
                and str(reply.get('returnedType', '')).casefold() in accepted,
                'No typed readback for ' + script + '.' + function)
        return reply['returned']

    def claw(self, function, returns, *args):
        return self.pap(CLAW, function, [FORM(PLAYER), *args], returns)

    def identity(self):
        self.active()
        result = self.domain.observe_actor(self.backend(self.session, self.until), {'reference': PLAYER, 'base': PLAYER_BASE})
        actor, row = result['actor'], result['providerObservation']['refs'][0]
        require(actor['loaded3D'] is True and row['cellForm'] == CELL and actor['sex'] == 'male'
                and actor['race'] in (ROSTER['race'], BEAST) and abs(actor['weight'] - ROSTER['weight']) <= 1e-4,
                'Expected a loaded male Nord or werewolf at the owned QASmoke station')
        return result

    def guard(self, race=None):
        observed = self.identity()
        actor = observed['actor']
        require(observed['incarnation'] == self.anchor['incarnation'] and (race is None or actor['race'] == race),
                'Player actor or race changed unexpectedly')
        return actor

    def write(self, script, function, args, returns='none', target=None, *, race=None):
        self.guard(race)
        require(self.record['pending']['write'] is None, 'Uncertain previous scene mutation')
        receipt = {'script': script, 'function': function, 'args': args, 'target': target}
        self.record['pending']['write'] = receipt
        self.save()
        receipt['reply'] = self.pap(script, function, args, returns, target)
        self.record['pending']['writes'].append(receipt)
        self.record['pending']['write'] = None
        self.save()
        return receipt['reply']

    def poll(self, check, accept, seconds, failure):
        end = min(self.until, time.monotonic() + seconds)
        while time.monotonic() < end:
            try:
                value = check()
            except RuntimeError as error:
                # Delayed reads can be retried. The preceding write is never repeated.
                if not (str(error).startswith('HTTP 504 api/tool/papyrus:') and 'was not dispatched within' in str(error)):
                    raise
            else:
                if accept(value):
                    return value
            time.sleep(.17)
        raise RuntimeError(failure)

    def race(self):
        return form_id(self.pap('Actor', 'GetRace', [], 'race', PLAYER))

    def transient(self):
        return any(self.pap('Actor', 'HasMagicEffect', [FORM(effect)], 'bool', PLAYER)
                   for effect in mirror.SCENE['startupEffects'])

    def return_to_human(self):
        if self.guard()['race'] == BEAST:
            require(self.pap('Quest', 'IsRunning', [], 'bool', QUEST) is True,
                    'Vanilla werewolf quest is not running')
            clock = self.pap('GlobalVariable', 'GetValue', [], 'float', DAYS)
            expiry = self.pap('GlobalVariable', 'GetValue', [], 'float', TIMER)
            require(math.isfinite(clock) and math.isfinite(expiry), 'Vanilla Beast Form timer is unavailable')
            # Finish through the vanilla quest. It owns equipment/animation cleanup.
            if expiry > clock:
                self.write('GlobalVariable', 'SetValue', [clock], target=TIMER, race=BEAST)

        def ready():
            return self.race() == ROSTER['race'] and self.claw('GetStatus', 'int') == 5 and not self.transient() and (
                self.pap('Actor', 'IsEquipped', [FORM(WOLF_SKIN)], 'bool', PLAYER) is False)

        self.poll(ready, bool, 172, 'The vanilla quest did not settle in human form')
        self.guard(ROSTER['race'])

    def human_materials(self):
        if self.claw('RequestCoatSurfaceAudit', 'bool') is not True:
            return None
        chunks = self.poll(lambda: self.claw('GetCoatSurfaceAuditChunks', 'string[]'), bool, 5,
                           'Live human colour audit did not complete')
        audit = json.loads(''.join(chunks))
        try:
            rgb = mirror.visible_source_colours(audit)
        except RuntimeError as error:
            if str(error) != 'Primary body skin or head hair tint unavailable or ambiguous':
                raise
            return None
        return {'audit': audit, 'rgb': rgb}

    def set_human(self, slot):
        colour = skin_argb(slot['skin']['rgb'])
        form = slot['hair']['form']
        require(self.pap('Game', 'GetNumTintsByType', [SKIN_TINT], 'int') == 1,
                'Expected one selected player skin-tone tint mask')
        require(self.claw('GetMorphFamily', 'string') == ROSTER['family'], 'Unexpected installed HIMBO family')
        self.write('Actor', 'UnequipAll', [], target=PLAYER, race=ROSTER['race'])
        self.write('Game', 'SetTintMaskColor', [colour, SKIN_TINT, 0], race=ROSTER['race'])
        self.write('ActorBase', 'SetHairColor', [FORM(form)], target=PLAYER_BASE, race=ROSTER['race'])
        sources = {}
        for name, value in slot['morphs'].items():
            args = [FORM(PLAYER), name, FIXTURE_KEY]
            call = ('SetBodyMorph', [*args, value]) if value else ('ClearBodyMorph', args)
            self.write('NiOverride', *call, race=ROSTER['race'])
            stored = self.pap('NiOverride', 'GetBodyMorph', args, 'float')
            require(abs(value - stored) <= 1e-5, 'Human source morph differs for ' + name)
            sources[name] = stored
        self.write('NiOverride', 'UpdateModelWeight', [FORM(PLAYER)], race=ROSTER['race'])
        self.write('Game', 'UpdateTintMaskColors', [], race=ROSTER['race'])
        self.write('Game', 'UpdateHairColor', [], race=ROSTER['race'])
        require(self.pap('Game', 'GetTintMaskColor', [SKIN_TINT, 0], 'int') & 0xFFFFFF == colour & 0xFFFFFF
                and form_id(self.pap('ActorBase', 'GetHairColor', [], ('colorform', 'form'), PLAYER_BASE)) == form,
                'Player skin or hair setter did not round-trip')
        expected = {'skin': [v / 255 for v in slot['skin']['rgb']],
                    'hair': [v * 2 / 255 for v in slot['hair']['rgb']]}

        def matches(observed):
            return observed and all(math.dist(observed['rgb'][part], expected[part]) <= .012 for part in expected)

        audit = self.poll(self.human_materials, matches, 12, 'Player body and hair materials did not acquire the selected tint')
        require(self.write(CLAW, 'Refresh', [FORM(PLAYER)], 'bool', race=ROSTER['race']) is True,
                'CLAW refused to capture the selected human appearance')
        return {'sourceMorphs': sources, 'expectedMaterialRgb': expected, **audit}

    def ready_wolf(self):
        return self.race() == BEAST and not self.transient() and self.claw('GetStatus', 'int') == 2

    def coat(self):
        return {'selectedCoat': self.claw('GetAppliedCoatPattern', 'string'),
                'coatStatus': self.claw('GetCoatPatternStatus', 'string')}

    def wolf_materials(self):
        require(self.claw('RequestCoatSurfaceAudit', 'bool'), 'Live wolf material audit was refused')
        chunks = self.poll(lambda: self.claw('GetCoatSurfaceAuditChunks', 'string[]'), bool, 6,
                           'Live wolf material audit did not complete')
        audit = json.loads(''.join(chunks))
        require(audit.get('schema') == 1 and audit.get('leaseRootCurrent') is True and audit.get('surfaces'),
                'Live wolf audit has no current material root')
        return audit

    def wolf(self, slot):
        quest = mirror.SCENE['initializerQuest']
        self.poll(lambda: (self.pap('Quest', 'GetCurrentStageID', [], 'int', quest),
                           self.pap('Quest', 'IsRunning', [], 'bool', quest)),
                  lambda result: result == (1, True), 45, 'Vanilla Beast Form initializer is unavailable')
        require(not any(self.pap('Actor', action, [], 'bool', PLAYER)
                        for action in ('IsDead', 'IsInCombat', 'IsOnMount')), 'Player cannot transform now')
        self.write('Spell', 'Cast', [FORM(PLAYER), None], target=mirror.SCENE['beastPower'], race=ROSTER['race'])
        self.poll(self.ready_wolf, bool, 65, 'Ordinary Beast Form did not settle')
        actor = self.guard(BEAST)
        coefficients = {}
        for name, expected in slot['expectedWolf'].items():
            value = self.claw('GetOwnMorph', 'float', name)
            stored = self.pap('NiOverride', 'GetBodyMorph', [FORM(PLAYER), name, mirror.MORPH_OWNER], 'float')
            require(abs(value - expected) <= 1e-5 and abs(stored - value) <= 1e-5,
                    'Actual wolf coefficient differs for ' + name)
            coefficients[name] = value
        require(self.claw('GetCoatPattern', 'string') == '', 'Review expects automatic coats')
        first = self.coat()
        coats = {'beforeRecovery': first, 'requestedAutomaticRecovery': False}
        if not first['selectedCoat'] and first['coatStatus'].endswith(': yielded to later coat writer'):
            # The released method clears the yielded lease and re-applies the
            # automatically selected pattern after the vanilla effects retire.
            coats['requestedAutomaticRecovery'] = self.write(CLAW, 'ClearCoatPattern', [FORM(PLAYER)], 'bool', race=BEAST)
            require(coats['requestedAutomaticRecovery'], 'Automatic coat recovery request was refused')
            try:
                self.poll(self.coat, lambda row: bool(row['selectedCoat']), 8,
                          'Automatic coat recovery remained unverified')
            except RuntimeError as error:
                if str(error) != 'Automatic coat recovery remained unverified':
                    raise
                coats['unverified'] = str(error)
        require(self.claw('GetCoatPattern', 'string') == '', 'The automatic coat policy changed')
        latest = self.coat()
        result = {'reference': actor['reference'], 'coefficients': coefficients, **latest, 'coatRecovery': coats}
        # Prove material ownership only when the public apply request reports
        # a coating. Missing/yielded coats still retain the gameplay run.
        if latest['selectedCoat']:
            result['materialAudit'] = self.wolf_materials()
        return result

    def topology(self):
        self.guard(BEAST)
        nonce = time.monotonic_ns() % 0x7FFFFFFE + 1

        def capture(method):
            value = json.loads(self.pap('CLAWVRModelTopology', method, [nonce], 'string'))
            require((value['schema'], value['pid'], value['nonce']) ==
                    ('claw-vr-model-topology/4', self.game['pid'], nonce), 'Unrelated player topology reply')
            return value

        initial = capture('Capture')
        result = (self.poll(lambda: capture('Read'), lambda row: row['status'] != 'pending',
                            7, 'Player topology is unavailable') if initial['status'] == 'pending' else initial)
        sample = result.get('sample', {})
        require(result['status'] == 'ready' and
                (sample.get('actor'), sample.get('base'), sample.get('race'), sample.get('cell')) ==
                tuple(int(form, 16) for form in (PLAYER, PLAYER_BASE, BEAST, CELL)),
                'Native topology does not describe the owned transformed player')
        self.guard(BEAST)
        world_id = sample['roots']['thirdPerson']
        require(any(root['id'] == world_id and all(root['roleGeometries']) for root in sample['distinctRoots']),
                'The active world body lacks CLAW role geometries')
        return result

    def execute(self, value):
        request = command(value)
        self.until = time.monotonic() + 280
        previous = self.record['commands'].get(request['requestId'])
        if previous:
            require(previous['request'] == request, 'Request identity already belongs to a different avatar action')
            return previous['reply']
        if request['action'] == 'status':
            return {'activeSlot': self.record['activeSlot'], 'race': self.guard()['race'],
                    'uncertain': self.record['pending'] is not None, 'headsetVisualVerified': False}
        require(not self.record['pending'] and not self.record.get('finished')
                and len(self.record['commands']) < 24, 'No new avatar writes are admitted')
        if request['action'] == 'finish':
            reply = {'status': 'finished', 'activeSlot': self.record['activeSlot']}
            self.record['finished'] = True
        else:
            self.session.phase('claw-vr-avatar-' + request['slot'], 285)
            self.record['pending'] = {'request': request, 'write': None, 'writes': []}
            self.save()
            try:
                self.return_to_human()
                slot = ROSTER['slots'][request['slot']]
                human = self.set_human(slot)
                beast = self.wolf(slot)
                topology = self.topology()
            except BaseException as error:
                self.record['pending']['error'] = str(error)
                self.save()
                raise
            reply = {'status': 'ready-for-headset-review', 'slot': request['slot'], 'human': human,
                     'wolf': beast, 'topology': topology, 'headsetVisualVerified': False,
                     'writes': self.record['pending']['writes']}
            self.record['pending'] = None
            self.record['activeSlot'] = request['slot']
        self.record['commands'][request['requestId']] = {'request': request, 'reply': reply}
        self.save()
        return reply


def run(session, slots):
    """Launcher entry point. Use the scene object for interactive selections."""
    slots = tuple(slots)
    require(slots and len(slots) <= 3 and all(slot in ROSTER['slots'] for slot in slots), 'Invalid avatar roster')
    scene = AvatarScene(session)
    return [scene.execute({'schemaVersion': 1, 'action': 'select', 'requestId': f'initial-{i}', 'slot': slot})
            for i, slot in enumerate(slots)]
