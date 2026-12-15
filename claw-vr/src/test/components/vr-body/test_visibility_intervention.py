import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from visibility_intervention import check_series, HIDDEN, VISIBLE


def example():
    rows = {}
    for index, (angle, side) in enumerate(
            (angle, side) for angle in ('neutral', 'downward') for side in ('before', 'after')):
        records = [{'name': name, 'appCulled': name in HIDDEN or name == 'fur_back'}
                   for name in sorted(VISIBLE | HIDDEN)]
        mesh = dict(id=42, geometryDetails=records, geometryDetailsComplete=True,
                    geometries=len(records), appCull={'effective': False})
        slot = dict(slot=2, item=0xCDD86, addon=0xCDD87, clone=42)
        sample = dict(actor=20, base=7, race=0xCDD84, sex=1, cameraStateId=9, cell=0x32AE7,
                      runtimeHandle=100, qpcBegin=2*index, qpcEnd=2*index+1, distinctRoots=[mesh],
                      views={'thirdPerson': dict(available=True, active=[slot], buffered=[]),
                             'firstPerson': dict(available=True, active=[], buffered=[])})
        rows[f'{angle}-{side}-series-topology-raw'] = dict(
            status='ready', pid=10, nonce=index, epoch=1, schema='claw-vr-model-topology/8', sample=sample)
    return dict(game={'pid': 10}, measurements=rows)


class VisibilityTest(unittest.TestCase):
    def test_mask_on_active_clone(self):
        self.assertEqual(check_series(example(), ['fur_back']), sorted(VISIBLE - {'fur_back'}))

    def test_unmodified_or_different_mask(self):
        for names in ([], ['body'], ['head'], ['fur_back', 'FUR_BACK']):
            with self.subTest(names=names), self.assertRaises(ValueError):
                check_series(example(), names)

    def test_discontinuities(self):
        for key, value in [('runtimeHandle', 10), ('qpcBegin', 1), ('actor', 21)]:
            data = example()
            data['measurements']['downward-after-series-topology-raw']['sample'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_series(data, ['fur_back'])

    def test_duplicate_and_incomplete_surface_readbacks(self):
        for duplicate in (True, False):
            data = example()
            mesh = data['measurements']['neutral-before-series-topology-raw']['sample']['distinctRoots'][0]
            if duplicate:
                mesh['geometryDetails'][0] = mesh['geometryDetails'][1]
            else:
                mesh['geometryDetailsComplete'] = False
            with self.assertRaises(ValueError):
                check_series(data, ['fur_back'])

    def test_second_active_or_buffered_attachment_invalidates_comparison(self):
        for view in ('firstPerson', 'thirdPerson'):
            for bank in ('active', 'buffered'):
                data = example()
                sample = data['measurements']['neutral-after-series-topology-raw']['sample']
                sample['views'][view][bank].append(dict(slot=2, item=0xCDD86, addon=0xCDD87, clone=42))
                with self.subTest(view=view, bank=bank), self.assertRaises(ValueError):
                    check_series(data, ['fur_back'])

    def test_refused_read_and_wrong_owner_are_not_negative_evidence(self):
        for problem in ('refused', 'pid', 'mask'):
            data = example()
            row = data['measurements']['downward-after-series-topology-raw']
            if problem == 'refused':
                row.pop('sample')
                row['status'] = 'refused'
            elif problem == 'pid':
                row['pid'] = 11
            else:
                row['sample']['distinctRoots'][0]['geometryDetails'][0]['appCulled'] = 0
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                check_series(data, ['fur_back'])
