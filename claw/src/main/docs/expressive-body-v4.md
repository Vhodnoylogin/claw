# Functional anatomy fields v4

V4 preserves the v1–v3 recipes and adds separate `CLAWArmBiceps` and
`CLAWArmTriceps` public channels. `CLAWArmGirth` now describes soft arm mass.
The two new channels affect opposite radial sides of the upper arm, with zero
support at the authored deltoid and forearm measurement regions. They do not
use the shoulder field as a substitute for upper-arm muscles. Both sexes use
the same continuous anatomical supports and their own serialized geometry.

The arm fields preserve arm length. Soft mass supplies broad radial padding
with partial radial equalization, rather than the muscle lobe function. The
current matrix partitions actual muscle and fat sources into these channels;
coefficient and function evaluation remains in the shared native evaluator.
This is an implemented distinction between input mechanisms, not visual acceptance.

## 0.12 rib-cage and abdomen candidate

`src/main/python/build-tools/torso_shape.py --input <current body directory>
--output <new directory>` stages equal model endpoints and the paired TRIs.
Use the current female breast-profile TRI with its fur-fit correction. The
tool narrows the neutral rib cage along X for both sexes. It retains the
female breast TRI and adds `CLAWTorsoRibcageWidth` independently of depth.
HIMBO pectoral controls and the CBBE, 3BA and BHUNP chest-width sliders map to
the new channel. Vanilla and classic UNP still provide weight-only inputs.

The abdominal triangle fields taper from model Z78 to Z96. BellyRound and
TorsoGirth leave skin above that boundary fixed. Fur follows the same frozen
skin attachments. The coordinate boundary is an authored exterior contour,
not a measurement of an internal diaphragm. Pair the generated TRIs with
the current `MorphLinks.xml`. This is an explicit staging step for the
candidate and preserves the default v4 reproduction path.

Measure the same NIF and TRI in Morphbench at neutral, isolated rib width,
and combined abdomen and girth before using the runtime fixture. Retain
surface, seam and posed clearance checks. The independent FSMP abdomen
trial uses a wolf-only skin driver. Morphbench verifies authored weights,
the motion configuration and geometry replay. Engine-side motion requires
its own controlled gravity-off/on run.

On 2026-11-29, `20261129-195708-bd26e2` verified the independent HIMBO and
3BA rib, abdomen and breast coefficients through live RaceMenu readback.
The unmodified FSMP paired runs `20261129-200039-8f71d3` and
`20261129-200414-b1d126` measured isolated abdomen driver drops of 0.818 and
0.925 GU on a held female and male wolf respectively at full belly morph.
Replaying those transforms over the candidate TRI and skin weights yields
0.181 and 0.208 GU P90 below the gravity-off state on the mobile skin. All
three runs restored the disposable TEST SE environment. The gravity tests
cover a held pose.

The locomotion comparison `20261129-204903-bf7324` and
`20261129-205026-dbbad0` used the same stock FSMP 4.1.1 DLL and abdomen NIF/TRI
with only the XML gravity factor changed. Both sexes completed verified walking
and running in third person after direct race changes. Median world-Z responses
relative to the animated spine differed by at most 0.00012 GU across the four
comparisons. Both sessions restored TEST SE.

Ordinary Beast Form then bound the intended gravity-on XML in
`20261129-205824-0c9a77` (male) and `20261129-210039-edb39f` (female).
The median relative response remained below 0.0001 GU in all four gait
windows. The female driver dropped 1.249 GU as a tutorial paused the game.
The following samples had identical root positions. That held response is
consistent with the stationary NPC evidence. Qualification remains limited
to held poses, and the source of the difference in motion is still open.
Both test profiles restored after subsequent failures. The male run's second
power cast did not settle and the female run encountered a modal during return.
The optional abdomen installer route remains experimental.

The bounded hip correction suppresses BellyRound on thigh-weighted skin, using
a smooth transition between 0.02 and 0.65 total thigh weight. It also retains
the already-authored upper abdominal dome, hip crease and upper-thigh forward
transition. The full upper abdominal forward amplitude remains 18 units; the
correction is not a uniform reduction of the maximum belly. V4 coat cards follow
their frozen skin-triangle roots for the belly field too.

**The abdomen/thigh intersection defect remains incomplete.** The earlier
normal/collapse checks did not detect nonadjacent surface crossings. The new
`body_clearance.py` diagnostic measures triangle/triangle distance and proper
edge/face piercings on the body skin after actual serialized LBS. It excludes
adjacent triangles, including neutral UV-weld equivalents. Its frozen masks
cover the abdomen and thigh-weighted surface, not the entire body or coat.
In the captured owner stance, the first frozen correction still has proper
crossings. Source generation or a passed normal test must not be presented as
collision safety. Further aesthetic/proportion iteration was stopped at the
owner's request; the remaining technical counts belong in the build checkpoint.

The actual pose comes from the retained 1 November observer capture of Grom
and Runa: pelvis, both thighs, both calves and Spine0/1/2. Globals are transformed
from world space by the inverse actor-root transform. For the real XP32
right-side aliases, the observed standard-name child's world transform times
inverse local transform reconstructs its weighted parent exactly. Other bones
retain pinned rest-local relations beneath the observed ancestors; this is not
a full live skeleton capture. Separate stress cases apply local-X hip/knee
edits at ±10, ±25 and ±45 degrees. The right controls intentionally use the
donor's `[LThg]` and `[LClf]` alias names to move the full descendant chain.

The new distance diagnostic requires NumPy, SciPy and Numba (measured environment:
2.5.3, 1.18.1 and 0.68.0). Its narrow phase tests all AABB-overlapping nonadjacent
pairs for proper piercings. AABB distance bounds safely prune exact minimum-distance
work. A zero clearance can also mean touching/coplanarity; that is reported separately
from proper piercing. No penetration-volume, renderer, collision-solver or whole-body
guarantee is inferred.

The fresh pipeline selects v4 by default and retains explicit v1/v2/v3 routes:

```powershell
python src/main/python/build-tools/fresh-body-pipeline.py --out '<new-build>' --expressive-version v4
```

Its current native fixture vectors live in
`src/test/resources/geometry/expressive-fixture-vectors-v4.json`. The female TRI
has 31 global morph names and the male 30. The separate current-TRI P1 profile
uses the exact v4 TRI while preserving the v3 profile and old artifacts. Final
`runtime/` carriers include named-morph and nominal motion bounds; their scope
and assumptions remain in their separate reports. They do not solve self-contact.

## Runtime physics budget

The optional abdomen rig has one dynamic bone and one constraint on a
kinematic spine anchor. The physics configuration defines no collision
shapes for the abdomen. The original optional FSMP tail has five dynamic
bones. Keep each effect independently selectable, with both off by default.
Breast motion remains off in the core 0.12 installer. In any future optional
breast-motion route, keep only the minimum drivers needed to preserve
left/right deformation. Do not add decorative chains.

FSMP time steps, solver iterations, distance culling and skeleton limits
are shared provider settings. CLAW does not overwrite them. In VR, spend
additional work first on fit and hand contact at nearby tail, ears, muzzle
and chest. Keep the FSMP chain lean. Before increasing the active collision
set or its update rate, benchmark the same pose and scene with the selected
options off and on. Record actual frame cost separately from the number of
authored bones or colliders.

## Abdomen writeback in ordinary Skyrim SE

The player trace in `20261129-213342-373c38` bracketed the stock FSMP
assignment and subsequent engine read. During a walk the median WORLD
write was 0.875 GU below the animated rest position. During a run it
was 0.361 GU below rest. LOCAL remained at rest and the next read
returned to the animated pose. Pausing prevents that recomposition
from immediately replacing the physics result.

A private provider build preserves the actual simulated position
relative to the animated spine for the one CLAW abdomen driver. It
restores its own last published LOCAL when the body resets or detaches.
Using the same provider, model, TRI, and movement conditions, gravity
on versus off displaced the full abdomen lower by a median 1.023 GU
walking and 0.196 GU running on the male, and 0.807 GU walking and
0.315 GU running on the female. Runs 213530/213727 and 213857/214026
used ordinary Beast Form, completed, and restored TEST SE.

The experimental abdomen option requires that provider behavior. Use
the supported Faster HDT-SMP installation for tail motion. The
provider and the CLAW archive stay separate.
