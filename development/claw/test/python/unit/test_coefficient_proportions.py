import hashlib,importlib.util,json,math,unittest
import sys
from pathlib import Path
import xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src/python/build-tools"))
import matrix_parts
spec=importlib.util.spec_from_file_location("refine",ROOT/'src/python/build-tools/refine-morph-links.py');refine=importlib.util.module_from_spec(spec);spec.loader.exec_module(refine)


def rules(family):
 # Retain the reviewed ordinary linear calibration at neutral actor weight .5.
 # Centered actor rows then contribute zero; the legacy helper intentionally
 # does not interpret actor scalars, constants or nonlinear lean extensions.
 # The shared native/WASM kernel is the full matrix evaluator.
 p=next(p for p in matrix_parts.load(ROOT / matrix_parts.CONFIG / matrix_parts.MORPH).findall("Profile") if p.attrib["family"]==family)
 return [dict(r.attrib) for r in p.findall("Rule") if r.get('source')
         and not r.get('source').startswith('$actor.') and r.get('function','linear')=='linear']


def compose(family,sources):
 sums={};caps={}
 for r in rules(family):
  t=r['target'];sums[t]=sums.get(t,0)+sources.get(r['source'],0)*float(r['gain']);caps[t]=float(r['cap'])
 return {k:max(0,min(1,v))*caps[k] for k,v in sums.items()}


class ProportionsTests(unittest.TestCase):
 def test_reviewed_policy_requires_exact_baseline(self):
  source=b'<MorphLinkProfiles schemaVersion="1"><Profile family="HIMBO"><Rule source="A" target="CLAWTorsoGirth" gain="2" cap="1" /></Profile></MorphLinkProfiles>'
  policy={'schemaVersion':1,'baseSourceSha256':hashlib.sha256(source).hexdigest(),'families':{'HIMBO':{'targetMultipliers':{'CLAWTorsoGirth':.5},'addRules':[]}}}
  result=refine.refine(source,policy);self.assertEqual(result.find('Profile/Rule').attrib['gain'],'1.0')
  with self.assertRaises(ValueError):refine.refine(source+b' ',policy)

 def test_calibrated_linear_zero_remains_neutral_at_neutral_actor_weight(self):
  for family in ['HIMBO','3BA','CBBE']:self.assertFalse(any(compose(family,{}).values()))

 def test_girth_quality_cap_preserves_subcap_slope_and_bounds_extremes(self):
  source=b'<MorphLinkProfiles schemaVersion="1"><Profile family="HIMBO"><Rule source="Bulk" target="CLAWTorsoGirth" gain="2" cap="1" /></Profile></MorphLinkProfiles>'
  policy={'schemaVersion':1,'baseSourceSha256':hashlib.sha256(source).hexdigest(),'families':{'HIMBO':{'targetMultipliers':{'CLAWTorsoGirth':.3},'targetCaps':{'CLAWTorsoGirth':.25},'addRules':[]}}}
  rule=refine.refine(source,policy).find('Profile/Rule').attrib
  output=lambda v:float(rule['cap'])*max(0,min(1,float(rule['gain'])*v))
  self.assertAlmostEqual(output(.1),.06)
  self.assertEqual(output(1),.25)
  for family in ['HIMBO','3BA','CBBE']:
   rr=rules(family);sample={r['source']:1e4 for r in rr if r['target']=='CLAWTorsoGirth' and float(r['gain'])>0}
   self.assertEqual(compose(family,sample)['CLAWTorsoGirth'],.25)

 def test_measured_male_roundness_preserves_more_range_than_live_saturation(self):
  actual={'BellyPot':.5,'BellyRounder':.2,'TorsoBelly':.6,'TorsoBellyChub':.35}
  value=compose('HIMBO',actual)['CLAWTorsoBellyRound']
  self.assertGreater(value,.7);self.assertLess(value,1)
  samples=[compose('HIMBO',{'BellyPot':v})['CLAWTorsoBellyRound'] for v in [-1,0,.1,.5,1]]
  self.assertEqual(samples,sorted(samples));self.assertEqual(samples[0],0);self.assertLess(samples[-1],1)

 def test_muscular_shoulders_and_human_chest_width_use_logical_sources(self):
  # V4 separates upper-arm muscles from shoulder bulk. The authored deltoid
  # budgets (.45/.12 per source unit) use the measured unit-field responses
  # recorded in anatomy-v4-calibration.json, rather than the old broad gains.
  self.assertAlmostEqual(compose('HIMBO',{'TorsoShoulderInc':.2})['CLAWTorsoShoulderGirth'],.2*.45/1.185114862837707)
  self.assertEqual(compose('3BA',{'ChestWidth':.9})['CLAWTorsoChestSize'],0)
  self.assertAlmostEqual(compose('3BA',{'ChestWidth':.9})['CLAWTorsoShoulderGirth'],.9*.12/1.2009408241978943)
  self.assertGreater(compose('HIMBO',{'TorsoWaistSize':.2})['CLAWTorsoWaistNarrow'],0)
  self.assertEqual(compose('HIMBO',{'TorsoWaistSize':-.4})['CLAWTorsoWaistNarrow'],0)

 def test_measured_muscle_bulk_counters_waist_shrink_across_independent_grid(self):
  # Independently serialized HIMBO _0 waist responses; the ratio was separately
  # confirmed equal at _1. These are source units, not six preset identities.
  for muscle in [0,.25,.5,.75,1]:
   for waist in [0,.25,.5,.75,1]:
    human_width=.02634494243768279*muscle-.021085090903294502*waist
    narrow=compose('HIMBO',{'Muscle':muscle,'TorsoWaistSize':waist})['CLAWTorsoWaistNarrow']
    if human_width>=0:self.assertEqual(narrow,0)
    else:self.assertGreater(narrow,0)
  self.assertEqual(compose('HIMBO',{'Muscle':.2,'TorsoWaistSize':.2})['CLAWTorsoWaistNarrow'],0)
  self.assertAlmostEqual(compose('HIMBO',{'TorsoWaistSize':.2})['CLAWTorsoWaistNarrow'],.76709574)

 def test_weight_only_female_breast_uses_the_bounded_weight_proxy(self):
  catalog=matrix_parts.load(ROOT / matrix_parts.CONFIG / matrix_parts.MORPH)
  target='CLAWTorsoBreastSize'
  for profile_id in ['CLAW.VanillaFemale.Weight1','CLAW.UNP.4.6.Weight1']:
   profile=catalog.find(f'Profile[@id="{profile_id}"]')
   rows=[r.attrib for r in profile.findall('Rule') if r.get('target')==target]
   # 0.40 is the existing neutral BHUNP coefficient on the same wolf morph.
   # Weight-only inputs scale up to that reference with the 25% increase.
   self.assertEqual(rows,[{'source':'$actor.weight','target':target,'gain':'0.50','cap':'1'}])
  for profile in catalog.findall('Profile[@sex="male"]'):
   self.assertFalse(any(r.get('target')==target for r in profile))

 def test_breast_transfer_retains_range_for_broader_v3_shape(self):
  # Real Mira/Runa observations: avoid the old Runa saturation while the larger
  # v3 field produces more breadth/downward growth at these lower coefficients.
  mira=compose('3BA',{'Breasts':.15})['CLAWTorsoBreastSize']
  runa=compose('3BA',{'Breasts':.28})['CLAWTorsoBreastSize']
  self.assertAlmostEqual(mira,.37099875)
  self.assertAlmostEqual(compose('3BA',{'Breasts':.03})['CLAWTorsoBreastSize'],.07419975)
  self.assertAlmostEqual(compose('CBBE',{'Breasts':.4})['CLAWTorsoBreastSize'],.7098077)
  self.assertEqual(compose('CBBE',{'Breasts':.8})['CLAWTorsoBreastSize'],1)
  self.assertAlmostEqual(compose('BHUNP',{'BreastWidth':.2})['CLAWTorsoBreastSize'],.117102273)
  profile=matrix_parts.load(ROOT / matrix_parts.CONFIG / matrix_parts.MORPH).find('Profile[@family="BHUNP"]')
  neutral=profile.find('Rule[@target="CLAWTorsoBreastSize"][@function="constant"]')
  self.assertEqual(float(neutral.get('gain')),.4)
  self.assertEqual(compose('3BA',{'Breasts':.5})['CLAWTorsoBreastSize'],1)
  self.assertGreater(runa,mira);self.assertLess(runa,.7)
  for family in ['HIMBO','3BA','CBBE']:
   rr=rules(family);self.assertLessEqual(len(rr),128)
   self.assertTrue(all(0<float(r['cap'])<=1 and math.isfinite(float(r['gain'])) for r in rr))
   for seed in range(8):
    src={r['source']:((seed+i)%7-3)/3 for i,r in enumerate(rr)}
    self.assertTrue(all(0<=v<=1 for v in compose(family,src).values()))


if __name__=='__main__':unittest.main()
