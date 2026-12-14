# Stationary VR wolf collider inspection

The disposable TEST VR fixture equips a male werewolf with colored outline
geometry for all 120 active capsules on 25 nodes. The single-node CBPC groups
use both controller spheres. Use the other VR inspection scene for first-person
body and shape comparison.

| Color | Capsule area |
| --- | --- |
| Gold | Both ears |
| Green | Muzzle and head |
| Violet | Tail |
| Cyan | Chest and trunk |
| Orange | Arms and forepaws |
| Pink | Legs and hind paws |

## Build and preflight

From the repository root, run:

~~~text
python -B src/test/resources/inspection/vr-addon/collider-showcase/stage.py --profile <fitted-capsules.json> --fixture <test_CLAW - VR CBPC Contact Fixture.esp> --tuning <CBPConfig_CLAWCBPCBench.txt> --skeleton <werewolf XP32 skeleton.nif> --pynifly <PyNifly addon> --morphbench <Morphbench checkout> --out <new detached directory>
~~~

The input hashes in the builder admit the rebuilt CLAW 0.11.0 stock-world
profile and the previously qualified bounded male contact fixture and CBPC
tuning. Use the exact pinned wolf body, RaceMenu VR provider and skeleton in a
fresh profile. Keep the standalone CBPC provider installed. Stage the generated
mod so the four listed CBPC configs and authored scene assets win.
Disable competing CBPC overrides for the run, including the adaptive CLAW
physics host, and select the core **None** motion option to isolate contacts.
Use the existing local provider setup and full profile restoration.

The builder computes weight 50, neutral TRI geometry, then converts the bank
to Float32 once. That bank supplies both the CBPC text and wire geometry.
Morphbench builds the displayed capsule surface. The harness tests that the
surface is on the fitted capsule and that all emitted vertices, skin owners,
weights and six emissive material colors survive NIF reread. The offline
receipt pins the body inputs, exact staged files and this tool's sources.
The 120 outlines contain 17,216 triangles. They never generate collision.

## Prepare the live scene

Use the owned VR launcher with its normal New Game bootstrap. After verifying
VFS and gameplay readiness, invoke the shared [room setup](../test_room.py)
to enter `QASmoke`, then spawn the wolf at the fixed west-floor point.

~~~python
room.position_player(session, 'collider')
prepare(session, cell_form=int(room.CELL, 16), floor_position=room.COLLIDER_WOLF,
        stage_receipt=receipt_path)
~~~

The runner resolves the exact normal-index fixture base and overlay item
through typed game calls, admits only a newly created dynamic wolf with the
expected race, sex and weight, applies the stationary controls and positions
it facing the player. It verifies that the actor root remains within
0.15 game units and checks the slot 60 wearable through show, hide and
show-again. The final state leaves the wires equipped. The on-disk receipt is
claw-vr-collider-showcase.json in the owned run directory. Retire a disposable
game with any uncertain write through the owning launcher.

## Headset acceptance

1. Stand at the review anchor. Walk around the wolf, confirm the body remains
   visible and inspect all six colored areas, including both ears and the tail.
2. Approach a surface with each real controller, hold briefly on the surface,
   then withdraw. Check both ears, muzzle, chest and tail first. Keep the
   opposite controller away. Compare the visible wire boundary with actual
   movement or sustained contact. If the witness is installed, arm it for the
   exact fixture actor, use one bounded contact sequence, and retain its raw
   result with independently observed controller and node transforms.
3. Compare contact on the same wolf with the showcase armor unequipped. The
   physics config stays loaded. Re-equip the wires to show their placement.
4. Retire the disposable session and verify profile restoration.

The stationary result records root stability. The skinned outlines can follow
bone movement from animation and contact. The stock CBPC API exposes scoped
contact callbacks without post-solver capsule enumeration. This scene displays
the configured fixed bank, so keep render observation, actual controller
overlap and contact callbacks as distinct evidence. The production adaptive
fit still has its own lifecycle and provider checks.
## Morphbench fit for the 0.14 split body

The [0.14 fit scene](morphbench-fit-0140.json) records ten edited Physics
workspaces. Each sex has a neutral, emphasis, long-muzzle, wide-muzzle and
mixed case at weight 50. The pinned model and TRI hashes refer to the split
world assets described in [the chest split](../../../../../../../claw/src/main/docs/core-chest-split.md).
Use these cases for the stationary wolf's world-body fixture. For the VRIK
player, first identify the loaded body and its TRI. The observed player
Body32 world path named the stock file while the BODY and chest shapes used
the add-on's namespaced first-person TRI.

The [player Neck scene](morphbench-fit-player-neck-0140.json) opens the
actual alias mesh and TRI at neutral, emphasis and mixed morph values.
Insert its six female or one male capsule under `NPC Neck [Neck]` in
Morphbench and reopen the export. The preview labels identify the new
capsules in this worksheet. Provider slot allocation is a separate game
integration step. The alias hides head and ear geometry for the player view.

Open the matching mesh, TRI and XP32 skeleton in Morphbench 0.9.0. Apply the
case's named morphs and import its rest CBPC projection. Match the projection
digest before editing. In the Physics workspace, apply the supplied local
endpoints and radius to the same bone and bank slot. Replace slot 20 through
Source Apply with a single-point CBPC sphere under Head. Preserve the
remaining slots and retain the same attachment for each changed slot.
Export the text and compare the local Float32 values after reopening it.
The complete authored sessions and exports are retained alongside their
hashed verification receipt in the local Builds archive.

Compare the new fit in profile at the nose, upper torso, distal ears and
tail. The female P1 regions retain the existing capsules while the bilateral
fit remains open. In Skyrim, the corresponding acceptance is a recorded
controller contact on the intended wolf and region.


## Isolated regional callback fixture for 0.14

The [single-contact scene](npc-single-contact-0140.json) uses the same room and
stationary male fixture with one authored receiver at a time and the left wand as
the only event source. Pick the corresponding male-neutral row in the 0.14
Morphbench fit. The bounded diagnostic index is reserved inside its disposable
profile. Each attempt verifies the winning VFS inputs, actor reference, loaded
BODY/HEAD/chest clone links, and neutral effective morphs. Use BeginNpcModel
from the [CLAW test witness](../../../../../../../claw/src/test/cpp/vr_npc_pose/README.md) for the model
read. Read the actual region bone and both wands in the same World Observer
sample.

Wait for the player and both wands to settle before the three-axis calibration.
Use the observed QASmoke tracking scale and fresh signed gaps to admit near and
far holds. Require the actor-specific CBPC callback only in the two attached-near
holds. Remove the exact primitive, verify the silent detached hold, return the
wand to neutral and disable the same disposable wolf. Record process exit and MO2
restoration on their own. The extended virtual travel can reach outside the
range of a person standing at this mark in a headset.

## Reciprocal two-wolf callback fixture for 0.14

The [two-wolf scene](npc-pair-contact-0140.json) creates two references with the
same actor base and places them at opposite marks. Orient and restrain the
actors before calling MoveTo with a fresh player reference. Check both actual
skeleton roots and nose-sphere centers in one Observer task before attaching.
The same test-only nose index is used against two distinct actor references.

Fit the virtual controller using the measured common translation of the player,
HMD and inactive controller. During each hold, grade the actual world overlap
and separation for both wolves in the same samples, then count native callbacks
over the inward-rounded clock interval. Watch A in one process and B in a fresh
process to test whether either reference can claim events from the other. Each
witness observes one recipient, so a peer's event count is unavailable in that
process. Keep callback results, ordinary game exit and profile restoration
separate.
