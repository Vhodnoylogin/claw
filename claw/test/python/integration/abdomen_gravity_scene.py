"""Observe the isolated abdomen FSMP trial without taking a screenshot."""

from pathlib import Path
import re
import statistics
import time

from breast_attachment_world import observe, request
from coat_regional_scene import CELL, require, tag
from fsmp_probe import relative
from publicity_se_scene import PublicityScene


PARENT, DRIVER = 'NPC Spine [Spn0]', 'CLAW Belly Motion'
MORPH = 'CLAWTorsoBellyRound'
CONTROL = 'SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWAbdomenTrial.xml'
GRAVITY = 'SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWAbdomenTrialGravity.xml'
SUBJECTS = {
    'male': ('himbo-baseline', 'CLAW.HIMBO.5.8.Geometry1', {'TorsoBelly': 1., 'BellyPot': 1.}),
    'female': ('cbbe-baseline', 'CLAW.3BA.2.48.Geometry1', {'Belly': 1., 'BigBelly': 1.}),
}


class AbdomenGravityScene(PublicityScene):
    def __init__(self, session, appearance, *, sex='female'):
        subject, self.profile, self.inputs = SUBJECTS[sex]
        super().__init__(session, appearance, subjects=(subject,))
        self.sex = sex
        self.preselected = True
        self.morph['coat'] = 'elegant-2k-2.1/timber'

    def inspect_coat(self, audit, pair, pattern):
        require(audit.get('schema') == 1 and audit.get('surfaces') and pattern, 'Missing transformed model audit')

    def run(self):
        pair, = self.pairs
        pair['morphs'] = {'human': self.inputs}
        self.session.phase('Prepare ' + self.sex + ' abdomen FSMP control', 110)
        self.create_pair(0, pair)
        fsmp_log = Path(self.session.state['configuration']['skse_logs'])/'hdtsmp64.log'
        offset = fsmp_log.stat().st_size if fsmp_log.is_file() else 0
        self.transform(0, pair)
        wolf = tag(0, 'Wolf')
        spec = self.spec(wolf)
        ref = spec['reference']
        selector = [{'form': ref}, {'form': '0x000CDD87'}]
        require(self.claw(wolf, 'GetMorphFamily') == self.profile, 'Unexpected body matrix')
        require(abs(self.claw(wolf, 'GetOwnMorph', 'float', MORPH) - 1.) < 1e-5, 'Full abdomen morph unavailable')

        def binding():
            value = self.papyrus('DynamicHDT', 'QueryCurrentPhysicsFile', [*selector, False], 'string')
            return value.replace('\\', '/').casefold()

        def driven_node():
            candidates = [DRIVER]
            if fsmp_log.is_file():
                with fsmp_log.open('rb') as stream:
                    stream.seek(offset)
                    tail = stream.read(2 * 1024 * 1024)
                renamed = re.findall(rb'Rename Bone CLAW Belly Motion -> '
                                     rb'(hdtSSEPhysics_AutoRename_Armor_[0-9A-F]{8} CLAW Belly Motion)\.', tail)
                candidates.extend(sorted({name.decode('ascii') for name in renamed}))
            require(len(candidates) <= 16, 'Too many candidate abdomen nodes in the per-run FSMP log')
            raw = self.tool('inspect', request(ref, tuple(candidates), (MORPH,)))
            available = [row['name'] for row in raw.get('nodes', ()) if row['status'] == 'available']
            require(len(available) <= 1, 'More than one abdomen node is visible on the test actor')
            return available[0] if available else None

        def observe_window(name):
            self.session.phase('Read abdomen physics ' + name, 55)
            driver_name = self.poll(driven_node, bool, 7., 'Owned actor has no observable FSMP abdomen node')
            names = (PARENT, driver_name)
            packet = request(ref, names, (MORPH,))
            samples = self.data['abdomenTrial'][name] = {'binding': binding(), 'driver': driver_name,
                                                       'frames': [], 'relative': []}
            last = None
            for _ in range(18):
                raw = self.tool('inspect', packet)
                samples['frames'].append(raw)
                self.save()
                pose = observe(raw, ref, spec['base'], names, (MORPH,), weight=pair['weight'], sex=int(self.sex == 'female'))
                require(raw['refs'][0]['cellForm'] == CELL and pose['morphs'][MORPH] == 1.,
                        'Actor left the test room or lost the abdomen morph')
                if last:
                    require(pose['guard'] == last['guard'] and pose['sample'] > last['sample'],
                            'Observed root or World Observer sequence changed')
                parent, driver = (pose['nodes'][name]['world'] for name in names)
                samples['relative'].append({'worldZ': driver['translation'][2] - parent['translation'][2],
                                            'local': relative(driver, parent)['translation']})
                last = pose
                time.sleep(.09)
            return samples

        self.data['abdomenTrial'] = {}
        self.poll(binding, lambda path: path == CONTROL.casefold(), 12., 'Body did not bind the trial XML')
        self.guard(wolf)
        self.papyrus('Actor', 'EnableAI', [False], 'none', ref, write=True)
        try:
            time.sleep(1.5)
            control = observe_window('control')
            self.guard(wolf)
            require(self.papyrus('DynamicHDT', 'ReloadPhysicsFile', [*selector, GRAVITY, False, False],
                                 'bool', write=True), 'FSMP refused the gravity XML')
            self.poll(binding, lambda path: path == GRAVITY.casefold(), 10., 'Gravity path was not bound')
            time.sleep(1.5)
            gravity = observe_window('gravity')
        finally:
            if not self.data['unknownMutation']:
                self.guard(wolf)
                self.papyrus('Actor', 'EnableAI', [True], 'none', ref, write=True)
        down = statistics.median(row['worldZ'] for row in control['relative']) - statistics.median(
            row['worldZ'] for row in gravity['relative'])
        noise = max(max(row['worldZ'] for row in lane['relative']) - min(row['worldZ'] for row in lane['relative'])
                    for lane in (control, gravity))
        self.data['abdomenTrial']['score'] = {'downGU': down, 'noiseRangeGU': noise,
                                             'qualified': down >= max(.04, 3. * noise)}
        self.data['status'] = 'ABDOMEN_SAMPLES_COMPLETE'
        self.save()
        require(self.data['abdomenTrial']['score']['qualified'], 'No qualified abdomen drop with stock FSMP')
        self.hide_pair(0)
        return self.data
