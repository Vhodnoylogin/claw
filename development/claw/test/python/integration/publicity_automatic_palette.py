"""Observe the reviewed palette's automatic choices in the SE photo room."""

from pathlib import Path
import xml.etree.ElementTree as ET

from coat_regional_readback import expected_paths, inspect_discrete_regions, verify_human
from coat_regional_scene import require, tag
from publicity_elegant_review import REVIEW, fixture_inventories
from publicity_red_hair_review import red_hair_pair
from publicity_se_scene import PublicityScene, load_scene


GROUPS = {'aia': ('warm', 'black'), 'ysolda': ('medium', 'auburn'), 'anwen': ('deep', 'red')}


def automatic_pairs():
    _, palette = load_scene(REVIEW)
    inventories = fixture_inventories()
    return [red_hair_pair() if pair['id'] == 'anwen' else dict(pair, inventory=inventories[pair['base']])
            for pair in palette['pairs'] if pair['id'] in GROUPS]


class PublicityAutomaticPalette(PublicityScene):
    def __init__(self, session, appearance, *, pairs=None, groups=None):
        targets = {pair['id']: pair for pair in (automatic_pairs() if pairs is None else pairs)}
        super().__init__(session, appearance, REVIEW, subjects=[pair['name'] for pair in targets.values()])
        self.groups = GROUPS if groups is None else groups
        mapping = ET.parse(Path(appearance) / 'CoatMapping.xml').getroot()
        require(mapping.get('regionalSeed') == 'reference', 'Expected the reviewed automatic palette')
        self.incompatible = {row.get('skinGroup'): (row.get('body').split(), row.get('hair').split())
                             for row in mapping.findall('AvoidPair')}
        self.options = {}
        for pair in self.pairs:
            pair.update(targets[pair['id']])
            self.options[pair['id']] = {tag_name: {choice.get('id'): expected_paths(appearance, choice.get('id'))
                for choice in mapping.findall(f'{tag_name}[@id="{group}"]/Variant')}
                for tag_name, group in zip(('SkinGroup', 'HairGroup'), self.groups[pair['id']], strict=True)}
        self.data['automaticPalette'] = {}

    def inspect_coat(self, audit, pair, pattern):
        options = self.options[pair['id']]
        skin_group, hair_group = self.groups[pair['id']]
        if skin_group not in ('dark', 'deep') or hair_group != 'black':
            require(not pattern.endswith(('/black', '/valley-black')), 'Automatic black failed its skin/hair gate')
        require(pattern in options['SkinGroup'], 'Body texture is outside its reviewed skin group')
        observed = {row['name'].casefold(): row['diffuseResource'].replace('\\', '/').lower()
                    for row in audit['surfaces'] if row['managed'] and row['diffuseResource']}
        hair = [choice for choice, paths in options['HairGroup'].items()
                if all(observed.get(name) == path.lower() for name, path in paths.items() if name != 'body')]
        require(len(hair) == 1, 'Expected one reviewed original hair material across all non-body surfaces')
        blocked_bodies, blocked_hair = self.incompatible.get(skin_group, ((), ()))
        require(pattern not in blocked_bodies or hair[0] not in blocked_hair,
                'A rejected regional texture combination resurfaced')
        paths = inspect_discrete_regions(audit, pair, options['SkinGroup'][pattern], options['HairGroup'][hair[0]])
        return {'body': pattern, 'hair': hair[0], 'paths': paths}

    def photograph(self):
        refs = self.lighting_refs()
        original = self.lights_disabled(refs)
        desired = [local not in self.lighting['modes']['single-fill'] for local in refs]
        try:
            self.set_lights_disabled(refs, desired)
            for index, pair in enumerate(self.pairs):
                self.session.phase('Read automatic original materials for ' + pair['name'], 135)
                self.create_pair(index, pair)
                wolf = tag(index, 'Wolf')
                first = None
                for suffix in ('first', 'repeat'):
                    if first is not None:
                        self.return_to_human(wolf, pair)
                        verify_human(self.audit(wolf), pair)
                    self.transform(index, pair)
                    label = f'{pair["id"]}-{suffix}'
                    materials = self.frame(label, pair, index, 90.)
                    model = self.data['rawAudits'][wolf][label]['before']['modelGeneration']
                    require(self.lights_disabled(refs) == desired and
                            (first is None or (materials == first['materials'] and model != first['modelGeneration'])),
                            'The automatic choice changed or the model was not recreated')
                    outcome = dict(materials=materials, modelGeneration=model)
                    self.data['automaticPalette'][label] = outcome
                    first = outcome
                    self.save()
                self.hide_pair(index)
        finally:
            if not self.data['unknownMutation']:
                self.set_lights_disabled(refs, original)
