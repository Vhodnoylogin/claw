"""Verify live rib, abdomen and breast morphs without taking screenshots."""

import re

from coat_regional_scene import require, tag
from publicity_se_scene import PublicityScene, load_scene


SUBJECTS = ('himbo-baseline', 'cbbe-baseline')
HUMAN_SHAPES = {'male': 'HIMBO - Body HP', 'female': '3BA'}
TNG_TORSO = re.compile(r'^ \(00000D67\)\[\d+\]/ \(FE[0-9A-F]{6}\) \[\d+%\]$')
WIDTH = 'CLAWTorsoRibcageWidth'
BELLY = 'CLAWTorsoBellyRound'
CHEST = 'CLAWTorsoChestSize'
BREAST = 'CLAWTorsoBreastSize'
TARGETS = WIDTH, BELLY, CHEST, BREAST
STAGES = {
    'male': {'neutral': {}, 'rib': {'PecsSize': .72, 'PecsMass': .25},
             'abdomen': {'TorsoBelly': .75}},
    'female': {'neutral': {}, 'rib': {'ChestWidth': .9},
               'abdomen': {'Belly': .7, 'BigBelly': .7}, 'breast': {'Breasts': .4}},
}


def subjects():
    _, palette = load_scene()
    return [pair for pair in palette['pairs'] if pair['name'] in SUBJECTS]


def observed_morphs(scene, actor):
    reference = {'form': scene.spec(actor)['reference']}
    values = {}
    for key in TARGETS:
        coefficient = scene.claw(actor, 'GetOwnMorph', 'float', key)
        applied = scene.papyrus('NiOverride', 'GetBodyMorph', [reference, key, 'CLAW.Distribution'], 'float')
        require(abs(coefficient - applied) < 1e-5, 'Native and applied RaceMenu coefficients differ for ' + key)
        values[key] = coefficient
    return values


def verify(sex, stages):
    neutral, rib, belly = (stages[step]['wolf'] for step in ('neutral', 'rib', 'abdomen'))
    expected = .604 if sex == 'male' else .666
    require(abs(rib[WIDTH]-expected) < 1e-5 and abs(neutral[WIDTH]) < 1e-5,
            'Rib width did not respond to the human chest-width inputs')
    require(belly[BELLY] > .3 and all(abs(neutral[key] - belly[key]) < 1e-5 for key in (WIDTH, CHEST, BREAST)),
            'Abdomen leaked into a rib or breast coefficient')
    if sex == 'female':
        breast = stages['breast']['wolf']
        require(breast[BREAST] > neutral[BREAST] + .2 and abs(breast[WIDTH] - neutral[WIDTH]) < 1e-5,
                'Female breast size and rib width are not independent')


class TorsoShapeScene(PublicityScene):
    def __init__(self, session, appearance):
        super().__init__(session, appearance, subjects=SUBJECTS)
        self.data['shapeChecks'] = {}
        self.morph['coat'] = 'elegant-2k-2.1/timber'
        self.preselected = True

    def prepare_human(self, pair, actor, audit):
        shape = HUMAN_SHAPES[pair['sex']]
        # TNG can dress the same NakedTorso ARMA under its own skin ARMO. The
        # launcher pins the winning MaleBody NIF/TRI before admitting that name.
        require(any(row['feature'] == 5 and (row['name'] == shape or
                    (pair['sex'] == 'male' and TNG_TORSO.fullmatch(row['name'])
                     and row['diffusePath'].replace('\\', '/').lower().endswith('/male/malebody_1.dds')))
                    for row in audit['surfaces']),
                f'Expected live {shape} skin on {actor}')
        return super().prepare_human(pair, actor, audit)

    def inspect_coat(self, audit, pair, pattern):
        # The material renderer is outside this numeric morph test.
        require(audit.get('schema') == 1 and audit.get('surfaces') and pattern, 'Missing transformed model audit')

    def run(self):
        for index, entry in enumerate(self.pairs):
            sex = entry['sex']
            values = STAGES[sex]
            all_keys = set().union(*(stage.keys() for stage in values.values()))
            baseline = dict(entry, morphs={'human': dict.fromkeys(sorted(all_keys), 0.)})
            if sex == 'female':
                baseline['profile'] = 'CLAW.3BA.2.48.Geometry1'
            self.session.phase('Verify installed human body and neutral wolf for ' + sex, 95)
            self.create_pair(index, baseline)
            human, wolf = tag(index, 'Human'), tag(index, 'Wolf')
            stages = self.data['shapeChecks'][sex] = {}
            for initial, (label, changed) in enumerate(values.items()):
                self.session.phase('Verify ' + sex + ' torso morph ' + label, 75)
                pair = dict(baseline, name=sex + '-' + label,
                            morphs={'human': dict(baseline['morphs']['human'], **changed)})
                if initial:
                    self.return_to_human(wolf, pair)
                    inputs = {actor: self.write_morph_sources(pair, actor) for actor in (human, wolf)}
                else:
                    inputs = {actor: self.data['humanInputs'][actor] for actor in (human, wolf)}
                require(inputs[human] == inputs[wolf], 'Human source twins have different slider values')
                self.transform(index, pair)
                require(self.claw(wolf, 'GetMorphFamily') == pair['profile'], 'Wrong live conversion matrix')
                stages[label] = {'input': inputs[wolf], 'wolf': observed_morphs(self, wolf)}
                self.save()
            verify(sex, stages)
            self.hide_pair(index)
        self.data['status'] = 'MORPH_CHECKS_COMPLETE'
        self.save()
        return self.data
