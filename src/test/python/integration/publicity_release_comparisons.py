"""Capture 0.12 body builds and automatic coat controls at the same wall."""

import math
import xml.etree.ElementTree as ET

from coat_regional_scene import require, tag
from publicity_automatic_palette import PublicityAutomaticPalette
from publicity_elegant_review import REVIEW, fixture_inventories
from publicity_morph_series import PublicityMorphSeries
from publicity_se_scene import SCENE, load_scene
from torso_shape_scene import HUMAN_SHAPES, TNG_TORSO


PRESETS = SCENE.parents[2] / 'fixtures/CLAW-Human-Contrast.xml'
BODY_CASES = {'himbo-baseline', 'cbbe-baseline'}
COAT_GROUPS = {
    'idgrod': ('pale', 'black'), 'olda': ('medium', 'black'), 'seren': ('tan', 'black'),
    'anwen': ('deep', 'black'), 'ysolda': ('medium', 'auburn'), 'argi': ('medium', 'gold'),
}
PROFILE_NAMES = {'thin': 'Slim', 'athletic': 'Muscular', 'heavy': 'Heavy'}
MORPH_KEYS = ('CLAWTorsoWaistNarrow', 'CLAWArmLean', 'CLAWArmBiceps', 'CLAWArmTriceps',
              'CLAWTorsoShoulderGirth', 'CLAWTorsoChestSize', 'CLAWLegThighGirth',
              'CLAWLegThighLean', 'CLAWTorsoBellyRound', 'CLAWTorsoBreastSize')
NEVERNUDE = {'male': ({'HIMBO - Boxers'}, '/clothes/prisoner/m/clothes.dds'),
             'female': ({'Bra', 'Panty'}, '/actors/character/female/femaleunderwear.dds')}


def verify_nevernude(audit, sex, actor):
    names, diffuse = NEVERNUDE[sex]
    rows = audit['surfaces']
    shape = HUMAN_SHAPES[sex]
    require(any(row['feature'] == 5 and (row['name'] == shape or (sex == 'male'
                and TNG_TORSO.fullmatch(row['name']) and row['diffusePath'].replace('\\', '/').casefold()
                .endswith('/male/malebody_1.dds'))) for row in rows), f'Expected live {shape} skin on {actor}')
    garments = [row for row in rows if (row.get('diffusePath') or '').replace('\\', '/').casefold().endswith(diffuse)]
    require(names.issubset(row['name'] for row in garments) or len(garments) == len(names),
            f'Expected live {sex} NeverNude garments on {actor}')


def body_pairs():
    _, scene = load_scene()
    return [pair for pair in scene['pairs'] if pair['name'] in BODY_CASES]


def colour_pairs():
    _, scene = load_scene(REVIEW)
    inventories = fixture_inventories()
    return [dict(pair, sex='female', inventory=inventories[pair['base']]) for pair in scene['pairs']
            if pair['id'] in COAT_GROUPS]


def body_builds(sex):
    root = ET.parse(PRESETS)
    profiles = {}
    for build, label in PROFILE_NAMES.items():
        name = f'CLAW Human Contrast - {sex.title()} {label}'
        preset, = root.findall(f'Preset[@name="{name}"]')
        endpoints = [{row.attrib['name']: float(row.attrib['value']) / 100.
                      for row in preset.findall(f'SetSlider[@size="{end}"]')}
                     for end in ('small', 'big')]
        require(endpoints[0] == endpoints[1], 'Photo stimulus must be independent of NPC weight')
        profiles[build] = {name: value for name, value in endpoints[0].items() if value}
    # Keep the three contrasts focused on waist, muscles and abdomen respectively.
    if sex == 'male':
        profiles['thin'].update(Lean=.95, TorsoWaistSize=.3, TorsoWidth=-.35, LegsThinner=.2)
        profiles['athletic'].update(ArmsBiceps=.68, ArmsBicepsBack=.45, PecsSize=.72,
                                    LegsThigh=.62, TorsoShoulderInc=.4)
        profiles['heavy'].update(BellyPot=.65, TorsoBelly=.75)
    else:
        profiles['athletic'].update(ChestDepth=.28, CalfSize=.22)
        profiles['heavy'].update(Belly=.8, BigBelly=.82)
    keys = sorted(set().union(*(values.keys() for values in profiles.values())))
    return {build: {key: values.get(key, 0.) for key in keys} for build, values in profiles.items()}


class PublicitySilhouetteSeries(PublicityMorphSeries):
    def __init__(self, session, appearance):
        super().__init__(session, appearance, 'elegant-2k-2.1/timber', subjects=BODY_CASES)
        self.builds = {sex: body_builds(sex) for sex in ('male', 'female')}
        for pair in self.pairs:
            sex = pair['sex']
            if sex == 'female':
                pair['profile'] = 'CLAW.3BA.2.48.Geometry1'
            pair['morphs'] = {'human': self.builds[sex]['thin']}

    def levels(self, family, base):
        return [(build, {'human': values}) for build, values in self.builds[base['sex']].items()]

    def prepare_human(self, pair, actor, audit):
        verify_nevernude(audit, pair['sex'], actor)
        return super().prepare_human(pair, actor, audit)

    def verify_morphs(self, actor, pair):
        family = self.claw(actor, 'GetMorphFamily')
        require(family == pair['profile'], 'Unexpected live morph family: ' + family)
        reference = {'form': self.spec(actor)['reference']}
        coefficients = {}
        for name in MORPH_KEYS:
            value = self.claw(actor, 'GetOwnMorph', 'float', name)
            applied = self.papyrus('NiOverride', 'GetBodyMorph', [reference, name, 'CLAW.Distribution'], 'float')
            require(math.isfinite(value) and abs(value - applied) < 1e-5, 'Live RaceMenu readback differs for ' + name)
            coefficients[name] = applied
        return {'family': family, 'coefficients': coefficients}

    def photograph(self):
        refs = self.lighting_refs()
        original = self.lights_disabled(refs)
        desired = [local not in self.lighting['modes']['single-fill'] for local in refs]
        try:
            self.set_lights_disabled(refs, desired)
            all_series = {}
            for family in ('himbo', 'cbbe'):
                self.data['series'] = {}
                self.photograph_morphs(family + '-baseline')
                current = self.data['series']
                thin, athletic, heavy = (current[build]['wolf']['coefficients'] for build in PROFILE_NAMES)
                for name, stronger, weaker in (
                    ('CLAWArmLean', thin, athletic), ('CLAWLegThighLean', thin, heavy),
                    ('CLAWArmBiceps', athletic, thin), ('CLAWTorsoShoulderGirth', athletic, thin),
                    ('CLAWLegThighGirth', athletic, thin), ('CLAWTorsoBellyRound', heavy, athletic),
                    ('CLAWTorsoBellyRound', heavy, thin),
                ):
                    require(stronger[name] - weaker[name] >= .1, 'Weak silhouette contrast: ' + name)
                all_series[family] = current
                self.data['bodyBuilds'] = all_series
                self.save()
        finally:
            if not self.data['unknownMutation']:
                self.set_lights_disabled(refs, original)


class PublicityCoatControls(PublicityAutomaticPalette):
    def __init__(self, session, appearance):
        super().__init__(session, appearance, pairs=colour_pairs(), groups=COAT_GROUPS)

    def prepare_human(self, pair, actor, audit):
        verify_nevernude(audit, pair['sex'], actor)
        skin = 'actors/character/female/femalebody_1.dds'
        # The covered 3BA accessory meshes use the skin shader with their own
        # neutral tint. The visible torso is the reference for the skin control.
        visible = [row for row in audit['surfaces'] if row['feature'] != 5
                   or (row.get('diffusePath') or '').replace('\\', '/').casefold().endswith(skin)]
        return super().prepare_human(pair, actor, {**audit, 'surfaces': visible})

    def photograph(self):
        refs = self.lighting_refs()
        original = self.lights_disabled(refs)
        desired = [local not in self.lighting['modes']['single-fill'] for local in refs]
        captured = {}
        try:
            self.set_lights_disabled(refs, desired)
            for index, pair in enumerate(self.pairs):
                self.session.phase('Photograph automatic colour for ' + pair['name'], 95)
                self.create_pair(index, pair)
                self.transform(index, pair)
                coat = self.frame('coat-' + pair['id'], pair, index, 90.)
                captured[pair['id']] = {'name': pair['name'], 'coat': coat,
                                        **self.data['humanInputs'][tag(index, 'Human')]}
                self.hide_pair(index)
            controls = {'skin': ('idgrod', 'olda', 'seren', 'anwen'), 'hair': ('olda', 'ysolda', 'argi')}
            for source, unchanged, material in (('skin', 'hair', 'body'), ('hair', 'skin', 'hair')):
                rows = [captured[subject] for subject in controls[source]]
                require(len({tuple(row[unchanged + 'RGB8']) for row in rows}) == 1
                        and len({tuple(row[source + 'RGB8']) for row in rows}) == len(rows)
                        and len({row['coat'][material] for row in rows}) >= 3,
                        'Photo controls did not distinguish ' + source)
            self.data['automaticPalette'] = captured
            self.data['colourControls'] = controls
            self.save()
        finally:
            if not self.data['unknownMutation']:
                self.set_lights_disabled(refs, original)
