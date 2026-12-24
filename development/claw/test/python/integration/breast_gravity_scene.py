"""Capture two breast sizes and FSMP bone transforms on a disposable SE actor."""

import time

from breast_attachment_world import observe, request
from coat_regional_scene import FLOOR_Z, ROLES, WALL_X, require, tag
from publicity_morph_series import PublicityBreastSeries


SIDES = 'L', 'R'
NODES = tuple(f'NPC {side} {part} P1' for side in SIDES for part in ('PreBreast', 'Breast'))
MORPH = 'CLAWTorsoBreastSize'
XML = 'SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWMotionFemale.xml'


class BreastGravityScene(PublicityBreastSeries):
    tri_factor = 1.
    samples = (('00', 0., 0.), ('80', .8, 1.))

    def __init__(self, session, appearance, coat, mode, *, verify_dynamic=False):
        super().__init__(session, appearance, coat)
        require(mode in ('tail-only', 'zero-gravity', 'gravity'), 'Unknown breast-physics variant')
        self.data.update(gravityMode=mode, gravitySamples={}, resumedSamples={})
        self.verify_dynamic = verify_dynamic

    def frame(self, label, pair, index, heading):
        if heading != 0.:
            return  # The matched profile is the comparison view.
        wolf = tag(index, ROLES[1])
        spec = self.spec(wolf)
        binding = self.papyrus('DynamicHDT', 'QueryCurrentPhysicsFile',
                              [{'form': spec['reference']}, {'form': '0x000CDD87'}, False], 'string')
        require(binding.replace('\\', '/').casefold() == XML.casefold(),
                'The female Body32 is not bound to the selected FSMP system: ' + binding)
        expected = pair['morphs']['wolf'][MORPH]
        query = request(spec['reference'], NODES, (MORPH,))
        raw_samples, poses = [], []
        held = False

        def sample():
            raw = self.tool('inspect', query)
            pose = observe(raw, spec['reference'], spec['base'], NODES, (MORPH,), weight=pair['weight'])
            require(abs(pose['morphs'][MORPH] - expected) < 1e-5, 'Effective breast morph changed')
            if poses:
                require(pose['guard'] == poses[-1]['guard'] and pose['sample'] > poses[-1]['sample']
                        and pose['time'] > poses[-1]['time'], 'Actor or sampling continuity changed')
            raw_samples.append(raw)
            poses.append(pose)

        def hold_profile():
            nonlocal held

            def turned():
                raw = self.tool('inspect', query)
                pose = observe(raw, spec['reference'], spec['base'], NODES, (MORPH,), weight=pair['weight'])
                left, right = (pose['nodes'][node]['world']['translation'] for node in NODES[::2])
                return right[0] - left[0] > 16. and abs(right[1] - left[1]) < 6.

            self.poll(turned, bool, 5., 'The actual breast anchors did not turn into profile')
            self.guard(wolf)
            self.papyrus('Actor', 'EnableAI', [False], 'none', spec['reference'], write=True)
            held = True
            if self.data['gravityMode'] != 'tail-only':
                args = [{'form': spec['reference']}, list(NODES[1::2])]
                self.guard(wolf)
                before = self.papyrus('DynamicHDT', 'TogglePhysics', [*args, False], 'bool[]', write=True)
                self.data.setdefault('dynamicReadback', {})[label] = before
                self.save()
                require(before == [True, True], 'FSMP did not report both breast bones dynamic')
                self.guard(wolf)
                disabled = self.papyrus('DynamicHDT', 'TogglePhysics', [*args, True], 'bool[]', write=True)
                require(disabled == [False, False], 'FSMP disable/restore receipt differs')
            # Turning and holding can shift the motion controller after the
            # initial marks check. Return both twins to the same capture marks.
            for role in ROLES:
                reference = self.spec(tag(index, role))['reference']
                self.papyrus('ObjectReference', 'SetPosition', [WALL_X, pair[role.lower() + 'Y'], FLOOR_Z],
                             'none', reference, write=True)
            time.sleep(1.5)
        try:
            materials = super().frame(label, pair, index, heading,
                                      prepare_capture=hold_profile if self.verify_dynamic else None)
            time.sleep(1.5)
            for _ in range(16):
                sample()
                time.sleep(.11)
            self.data['gravitySamples'][label] = {'binding': binding, 'observations': raw_samples}
            self.save()
        finally:
            if held and not self.data['unknownMutation']:
                self.guard(wolf)
                self.papyrus('Actor', 'EnableAI', [True], 'none', spec['reference'], write=True)
        if held and self.data['gravityMode'] == 'gravity':
            time.sleep(.5)
            for _ in range(8):
                sample()
                time.sleep(.11)
            self.data['resumedSamples'][label] = raw_samples[16:]
            self.data['gravitySamples'][label]['observations'] = raw_samples[:16]
            self.save()
        return materials
