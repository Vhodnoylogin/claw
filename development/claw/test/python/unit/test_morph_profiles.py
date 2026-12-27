import sys
import hashlib
from collections import Counter
from pathlib import Path
import importlib.util
import unittest
import xml.etree.ElementTree as ET
import math
import struct

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src/python/build-tools"))
import matrix_parts
SPEC=importlib.util.spec_from_file_location('claw_calibration',ROOT/'src/python/build-tools/morph_calibration.py')
cal=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(cal)


class IndexedMatrixTests(unittest.TestCase):
    def test_sparse_sources_reproduce_legacy_rows_in_order_with_one_read_per_part(self):
        base = ROOT / matrix_parts.CONFIG
        used = set()
        for name, count, pin in (
            ("MorphLinks.xml", 727, "b1ceb5b1cb202bd7c2a12423aac6d4f1986483c7915cddef3e9433fe68f5a91f"),
            ("CoatMatrix.xml", 21, "dd176ce852ab4a9c5cfbe2336c5a3790ab2db647532af737d62e20ef828df670"),
        ):
            reads = Counter()

            def read(part):
                reads[part] += 1
                return (base / part).read_bytes()

            index = (base / name).read_bytes()
            self.assertNotIn(b"<Rule", index)
            root, parts = matrix_parts.resolve(index, read, expand=True)
            self.assertGreater(len(parts), 1)
            self.assertEqual(reads, Counter(parts.keys()))
            self.assertEqual(len(root.findall(".//Rule")), count)
            self.assertEqual(hashlib.sha256(matrix_parts.interchange(root)).hexdigest(), pin)
            used.update(parts)
        self.assertEqual(used, {p.relative_to(base).as_posix() for p in (base / "matrices").glob("*.xml")})

    def test_ambiguous_unsafe_and_recursive_parts_fail(self):
        def index(refs):
            return b'<CoatMatrix schemaVersion="2">' + refs + b'</CoatMatrix>'
        ref = b'<Part name="coat-one"/>'
        prefix = b'<MatrixPart schemaVersion="1" name="coat-one">'
        suffix = b'</MatrixPart>'
        valid = prefix + b'<Rule source="seed" target="coat.red" gain="1" cap="1"/>' + suffix
        for bad in (b"", ref + ref, b'<Part name="coat-../x"/>', b'<Part name="morph-test"/>',
                    b'<Part name="coat-1" path="untrusted"/>', ref + b"<Rule/>"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                matrix_parts.resolve(index(bad), lambda path: valid)
        for bad in (prefix + ref + suffix, prefix + suffix, valid.replace(b"coat-one", b"coat-two"),
                    valid + b" " * 65536, valid + b"<x/>", valid.replace(b"Rule ", b"Rule>text</Rule><Rule ")):
            with self.subTest(bad=bad[:80]), self.assertRaises(ValueError):
                matrix_parts.resolve(index(ref), lambda path: bad)


class ShippedFamilyTests(unittest.TestCase):
    def setUp(self):
        self.root=matrix_parts.load(ROOT / matrix_parts.CONFIG / matrix_parts.MORPH)
        self.profiles={(node.attrib['sex'],node.attrib['family']):node for node in self.root.findall('Profile')}

    def rules(self,family):
        """Legacy calibrated linear submatrix, at neutral actor weight (0.5).

        The old calibration helper is not a second function/scalar evaluator.
        Centered actor rows have zero combined contribution at neutral weight;
        function-based lean extensions and all actor/constant rows stay outside
        these retained shape regressions. Native/WASM checks cover full math.
        """
        sex='male' if family=='HIMBO' else 'female'
        return [{'source':r.attrib['source'],'target':r.attrib['target'],'gain':float(r.attrib['gain'])}
                for r in self.profiles[sex,family]
                if r.get('source') and not r.get('source').startswith('$actor.')
                and r.get('function','linear')=='linear']

    def test_families_have_explicit_identities_and_no_implicit_activation(self):
        expected={('male','HIMBO'):'CLAW.HIMBO.5.8.Geometry1',
                  ('female','CBBE'):'CLAW.CBBE.2.0.3.Geometry1',
                  ('female','3BA'):'CLAW.3BA.2.48.Geometry1',
                  ('female','BHUNP'):'CLAW.BHUNP.3.34.AdvancedV4',
                  ('female','UNP'):'CLAW.UNP.4.6.Weight1',
                  ('male','Vanilla'):'CLAW.VanillaMale.Weight1',
                  ('female','Vanilla'):'CLAW.VanillaFemale.Weight1'}
        self.assertEqual(len(self.root.findall('Profile')),7)
        self.assertEqual({key:node.get('id') for key,node in self.profiles.items()},expected)
        self.assertEqual(len({node.get('id') for node in self.profiles.values()}),7)
        self.assertIsNone(self.root.find('Defaults'))
        for (sex,family),profile in self.profiles.items():
            self.assertEqual(profile.get('sex'),sex)
            self.assertTrue(profile.get('version'))
            self.assertTrue(profile.get('calibration'))
            self.assertTrue(any(rule.get('source')=='$actor.weight' for rule in profile))
            if family=='Vanilla':
                self.assertEqual(profile.get('version'),'game-weight-v1')
                body=[r for r in profile if not r.get('source','').startswith('$human.')
                      and not (r.get('source')=='' and r.get('target') in {'CLAWHeadSize','CLAWHeadEarSize','CLAWTailLength','CLAWArmClawLong','CLAWLegClawLong'})]
                self.assertEqual({rule.get('source') for rule in body},{'','$actor.weight'})
                self.assertTrue(any(rule.get('source')=='$human.height' for rule in profile))
                self.assertTrue(any(rule.get('source')=='$human.face.noseLength' for rule in profile))
                self.assertTrue(all((rule.get('function')=='constant') == (rule.get('source')=='') for rule in profile))

    def test_classic_unp_uses_weight_and_generic_traits_without_invented_body_keys(self):
        # Renewal 4.6 supplies _0/_1 meshes, not runtime BodySlide TRI inputs.
        # Reuse the Vanilla mechanical contract without claiming a UNP fit.
        unp=self.profiles['female','UNP']
        self.assertEqual(unp.get('version'),'4.6')
        self.assertEqual(unp.get('calibration'),'vanilla-female-weight-contract1')
        self.assertEqual([rule.attrib for rule in unp],
                         [rule.attrib for rule in self.profiles['female','Vanilla']])
        sources={rule.get('source') for rule in unp}
        self.assertTrue(sources <= {'','$actor.weight','$human.height',
                                   '$human.face.noseLength','$human.face.jawForward',
                                   '$human.face.chinForward','$human.face.jawWidth',
                                   '$human.face.chinWidth'})
        self.assertIn('$actor.weight',sources)
        self.assertIn('$human.height',sources)
        self.assertNotIn(('male','UNP'),self.profiles)

    def test_actual_source_girth_sign_is_preserved(self):
        for family in ('CBBE','3BA'):
            rules=self.rules(family)
            arms=next(r for r in rules if r['source']=='Arms' and r['target']=='CLAWArmGirth')
            self.assertLess(arms['gain'],0)
            self.assertGreater(cal.compose(rules,{'Arms':-.5})['CLAWArmGirth'],0)
            self.assertEqual(cal.compose(rules,{'Arms':.5})['CLAWArmGirth'],0)

    def test_breast_size_is_female_and_based_on_authored_shape(self):
        self.assertFalse(any(r['target']=='CLAWTorsoBreastSize' for r in self.rules('HIMBO')))
        for family in ('CBBE','3BA'):
            self.assertGreater(cal.compose(self.rules(family),{'Breasts':.2})['CLAWTorsoBreastSize'],0)
            self.assertTrue(any(r['source']=='BreastsSmall' and r['gain']<0 for r in self.rules(family)))

    def test_himbo_actual_slim_and_heavy_waist_inputs_keep_geometric_direction(self):
        rules=self.rules('HIMBO')
        # Actual manual-scene inputs; positive HIMBO waist field narrows.
        self.assertAlmostEqual(cal.compose(rules,{'TorsoWaistSize':.2})['CLAWTorsoWaistNarrow'],.76709574)
        self.assertEqual(cal.compose(rules,{'TorsoWaistSize':-.4})['CLAWTorsoWaistNarrow'],0)

    def test_full_canonical_rules_are_active_finite_unique_and_have_consistent_caps(self):
        f32=lambda value:struct.unpack('<f',struct.pack('<f',float(value)))[0]
        epsilon=f32(1e-6)
        for identity,profile in self.profiles.items():
            rules=[rule.attrib for rule in profile]
            # V4 file-family matrices share the 256-edge native/WASM budget;
            # Papyrus arrays and historical co-save versions keep their limits.
            self.assertLessEqual(len(rules),256)
            self.assertEqual(len(rules),len({(r['source'],r['target']) for r in rules}))
            self.assertLessEqual(len({r['target'] for r in rules}),64)
            caps={}
            for rule in rules:
                with self.subTest(profile=identity,source=rule['source'],target=rule['target']):
                    self.assertTrue(math.isfinite(f32(rule['gain'])))
                    self.assertGreater(abs(f32(rule['gain'])),epsilon)
                    cap=f32(rule['cap'])
                    self.assertTrue(math.isfinite(cap) and 0<cap<=1)
                    self.assertEqual(caps.setdefault(rule['target'],cap),cap)
                    function=rule.get('function','linear')
                    self.assertIn(function,{'linear','positive','negative','smoothstep','power','constant'})
                    self.assertEqual(rule['source']=='',function=='constant')
                    if function=='constant':self.assertTrue(math.isfinite(f32(rule['value'])))

    def test_ordinary_calibrated_submatrices_preserve_zero_at_neutral_actor_weight(self):
        for family in ('HIMBO','CBBE','3BA'):
            self.assertTrue(all(value==0 for value in cal.compose(self.rules(family),{}).values()))

    def test_observed_muscular_human_keeps_nontrivial_pecs_signal(self):
        # Manual-scene regression: these nonzero source shapes previously gave
        # an almost zero pecs response. Waist direction has a separate geometry
        # regression; global muscle legitimately counters waist narrowing.
        wolf=cal.compose(self.rules('HIMBO'),{
            'PecsMass':.25,'PecsSize':.5,'TorsoWaistSize':.2,'Muscle':.2})
        self.assertGreater(wolf['CLAWTorsoChestSize'],.2)
        self.assertLessEqual(wolf['CLAWTorsoChestSize'],.4)

    def test_observed_heavy_humans_reach_distinct_bounded_belly_shapes(self):
        male=cal.compose(self.rules('HIMBO'),{
            'BellyPot':.5,'BellyRounder':.2,'TorsoBelly':.6,'TorsoBellyChub':.35})
        female=cal.compose(self.rules('3BA'),{'Belly':.7,'BigBelly':.7})
        self.assertGreater(male['CLAWTorsoBellyRound'],.7)
        self.assertGreater(female['CLAWTorsoBellyRound'],.9)
        self.assertLessEqual(male['CLAWTorsoBellyRound'],1)
        self.assertLessEqual(female['CLAWTorsoBellyRound'],1)


if __name__=='__main__':unittest.main()
