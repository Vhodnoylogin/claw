"""Photograph one human and their werewolf twin at three morph intensities."""

import json

from coat_regional_readback import expected_paths
from coat_regional_scene import ROLES, require, tag
from publicity_se_scene import PublicityScene, SCENE


class PublicityMorphSeries(PublicityScene):
    def __init__(self, session, appearance, coat, scene_path=SCENE, *, subjects=None):
        super().__init__(session, appearance, scene_path, subjects=subjects)
        expected_paths(appearance, coat)
        self.morph['coat'] = coat
        self.data['seriesCoat'] = coat
        self.data['series'] = {}

    def levels(self, family, base):
        stimuli = self.morph['families'][family]
        middle = {'human': {name: value * .5 for name, value in stimuli['human'].items()},
                  'wolf': stimuli['halfWolf']}
        strong = {side: stimuli[side] for side in ('human', 'wolf')}
        return (('00', base['morphs']), ('50', middle), ('100', strong))

    def photograph_morphs(self, case):
        family, _, _ = case.partition('-')
        index, base = next((i, pair) for i, pair in enumerate(self.pairs) if pair['name'] == case)
        self.session.phase('Prepare reusable human and wolf twins for ' + family, 110)
        self.preselected = True
        self.create_pair(index, base)
        human, wolf = (tag(index, role) for role in ROLES)
        original = {actor: self.spec(actor) for actor in (human, wolf)}
        for stage, (level, values) in enumerate(self.levels(family, base)):
            self.session.phase(f'Photograph {family} morph stage {level}', 100)
            pair = dict(base, morphs=values, name=f'{family}-{level}')
            if stage:
                self.return_to_human(wolf, pair)
                inputs = {actor: self.write_morph_sources(pair, actor) for actor in (human, wolf)}
            else:
                inputs = {actor: self.data['humanInputs'][actor] for actor in (human, wolf)}
            require(inputs[human] == inputs[wolf], 'Same-stage human twins have different inputs')
            self.transform(index, pair)
            observed = self.verify_morphs(wolf, pair)
            require(all(original[actor] == self.spec(actor) for actor in (human, wolf)),
                    'The series replaced an actor')
            for view, heading in (('front', 90.), ('profile', 0.)):
                self.frame(f'{family}-{level}-{view}', pair, index, heading)
            self.data['series'][level] = {'actors': original, 'humanInputs': inputs, 'wolf': observed}
            self.save()
        self.hide_pair(index)
        self.save()

    def run_series(self, family):
        require(family in self.morph['families'], 'Unknown body family for the photo series')
        return self.run(f'{family}-baseline')


class PublicityBreastSeries(PublicityMorphSeries):
    """Isolate the CBBE breast input and photograph the wolf up close."""

    def __init__(self, session, appearance, coat, scene_path=SCENE):
        super().__init__(session, appearance, coat, scene_path)
        stage = json.loads(scene_path.read_bytes())['stage']
        self.camera_drive.update(x=stage['cameraX'] - 110., y=stage['wolfY'], z=stage['cameraZ'] + 27.)
        self.data['trialTriFactor'] = self.tri_factor

    def levels(self, family, base):
        require(family == 'cbbe', 'The breast comparison requires the CBBE matrix')
        for label, source, coefficient in self.samples:
            values = {side: base['morphs'][side].copy() for side in ('human', 'wolf')}
            values['human']['Breasts'] = source
            values['wolf']['CLAWTorsoBreastSize'] = coefficient
            yield label, values


class PublicityBreastAmplification(PublicityBreastSeries):
    """Use the released CBBE matrix with the 2.5× diagnostic TRI."""

    tri_factor = 2.5
    samples = (('00', 0., 0.), ('reference', .4 / 1.59706732, .4), ('250', 1. / 1.59706732, 1.))


class PublicityBreastCandidate(PublicityBreastSeries):
    """Use the 0.12 candidate CBBE matrix with the depth-biased TRI."""

    tri_factor = 1.
    samples = (('00', 0., 0.), ('40', .4, .7098077), ('80', .8, 1.))
