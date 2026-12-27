# CLAW VR inspection scenes

The [scene catalogue](resources/inspection/vr-addon/README.md) lists the existing fixtures.
Keep live profiles, saves, captures and measurement output outside this repository.

## CBPC contact checks

Use the [optional overlay build](../README.md#build-and-check) with diagnostic
logging. Keep the test-only [Papyrus reader](components/contacts/CLAWContactReadback.psc)
and its disposable actor fixture out of the player ZIP. Use the shared launch
queue for each isolated session. Start with MorphBench, then exercise the
matching VR files. Retain the exact provider and asset hashes for replay.

- Check the actual player sex before transforming. The installed alias must
  match the active body. Compare the full runtime shape roster and hidden
  flags against MorphBench with file visibility enabled. Require the active
  wrist, all 22 aliases and the posture helpers before inspecting the eyes.
- For ordinary Beast Form, allow the Companions initializer to reach stage 1,
  cast once, check the race, live biped, timer quest and morph status. Keep
  reading lifecycle events during the transition. The race's skin can be
  active even when inventory `IsEquipped` returns false. Verify the natural
  return, loss of the wolf graph and the original VRIK values. Separately
  exercise two fast transitions and require a new full bank each time.
- For a stationary NPC, verify the actor ID, sex and registration on the
  native acknowledgment. The Papyrus reader's `sex` field describes the
  player even when querying an NPC slot. Calibrate unpressed virtual hands
  against the live wand nodes. Hold both away, move one to a receiver, and
  record the distant hand as a control. An idle animation can move the target
  after aiming. Measure the signed gap on the *arrived* pose. Repeat after
  moving away. A right-hand approach can open `WSActivateRollover` and
  prevent further input. End the session if the driver refuses the move.
  A far control before a contact cannot establish a later withdrawal.
- Pair `CLAW wands` and `CLAW receivers` samples from the same observation.
  The latter contains timestamp, actor and accepted token followed by each
  receiver's name, 3×3 scaled rotation, world translation and scalar scale.
  Reconstruct the accepted bank by actor, registration and generation from
  `CLAW posed VR ACK` full records and deltas. Never bridge missing tokens.
- Require an actual `CLAW CBPC event` for the actor, sex and receiver during
  the held interval and a silent far control. Callbacks identify a node shared
  by several slots. Attribute a hand only through isolation. Reception time
  cannot establish the solver frame, per-slot registration or physical force.
  The updated bank may be in flight even when the prior token is known.
- Repeat without CBPC to check the appearance and return path. Verify the
  production ZIP separately with trace recording disabled. Check the queue
  receipt, restored files and removed temporary profile after every run.

### Replay directed NPC contacts

Add `--probes <path-to-json>` to `replay-vr-contacts` for a diagnostic
trace. Supply a JSON array with one record per controller movement. For example,

```json
[
  {"actor": 42, "slot": 20, "node": "CLAWContactNoseReceiver", "hand": "left",
   "far": [1000000, 1750000], "hold": [2500000, 7500000]}
]
```

Replace the example values with the decimal NPC form ID and measured
microsecond timestamps of the first and last held `CLAW wands` samples.
Choose the two windows from controller arrival and stability, independently
of callbacks. Each must have at least two measured samples. Both wands
must stay within 0.06 GU of the initial positions in each interval. Use the
pinned stock wand spheres (radius 3 GU). Keep the other hand clear of all
regions for the whole target interval. The control requires both hands
clear of all regions and no provider events for the actor.

The contact report records the number of overlapping samples, matching
receiver callbacks, nearest time separation and independent control result.
A callback and an overlap within a hold do not identify a solver tick or
the specific primitive on a shared node. An unconfirmed probe fails the
command after writing the report. A truncated receiver line from older
traces can be ignored only after the last requested interval. The report
records this in `ignoredPostProbeTail`.

## Looking down from the werewolf torso

Use the disposable TEST VR female 3BA scene in QASmoke. Confirm the exact player,
game session, generation, 3D attachment, input body, TRI and pose before comparing
views. The human control uses NeverNude. Transform once, keep the controller
poses and tracking origin unchanged, and let the player return naturally.
Inspect both held eye images for each pose. Discard the first capture after a turn.

| Pose | What to inspect |
| --- | --- |
| Straight ahead and 35° up | Clear central view and no hanging triangles |
| 55° left and right | No face, neck interior or detached strips |
| 25° down | Hands move with controllers and remain attached |
| 60° and 75° down | A continuous exterior torso where visible, without looking through the chest or fur |

Use [gaze_sweep.py](components/vr-body/gaze_sweep.py) to check a complete directional
run. The separate paired comparison uses 0°, 60° and 75° for the human and wolf.
Record live head distances and the near plane. A clear view of the floor does
not establish correct placement of the chest. Revert any temporary VRIK settings
with readback, verify the original HMD pose, exit and profile recovery.

[avatar_torso.py](components/vr-body/avatar_torso.py) requires a native, actor-bound
post-VRIK sample and the exact retained mesh. Use --layout split-chest-0140.
Only supply --world-forward X Y Z with a matching world-space direction normal to
that sample's near plane. Without it there is no oriented center line.
[surface_probe.py](components/vr-body/surface_probe.py) also supports exploratory
diagnostics on fully weighted faces selected from a partial pose. Report coverage.
Positive depth on a back face means a ray exits the locally oriented surface.
Depth below the near plane explains clipping only for the given camera.
A center proxy, back face, missing hit or sphere margin alone cannot certify
eye containment, visible pixels or headset comfort.

## Player attachment diagnostic

The [test-only patch](resources/inspection/vr-addon/player-hand-attachment.patch)
is an isolated comparison against the original XP32 skeleton. Apply to a
disposable copy of CLAW 428fc68 with git apply from the project root. The
target Plugin.cpp SHA-256 with LF endings is
6f3e8027b150a28f16557a71f864d082395879fea2b6b352685ab58208b1df40.
It is excluded from normal builds. It renames unweighted leaf nodes on the
owned player graph and attaches a temporary empty hand marker. It neither
rewrites the shared skeleton nor edits VRIK's bone lookup table.

Use the same human and wolf control above. Compare the default VRIK values
10/13 with temporary headInFrontDistance 16 and headAboveDistance 23 on the
wolf only. Recheck all influential nodes of body_CLAWChest from its actual
palette, compare controller tracking, and restore all settings before reversion.
The camera diagnostics used a build without the optional adaptive contact
header. The left arm is asymmetric, and exterior body coverage remains open.
Do not install this patch as a player fix.

## TEST VR player posture and source colour controls

Use the right-handed 3BA test scene with VRIK, the stock XP32 skeleton
(b64b614d06eb854512ef4a9d6b08777fe0f9580f47d495d20db16dabb9fc2dd0)
and separate ordinary Beast Form casts in fresh worlds. The main-task adapter
in [VRPlayerRig.cpp](../../claw/src/cpp/src/VRPlayerRig.cpp) connects
the two empty left tracking anchors while leaving the skinned chain and
camera alone. The approved comparison baseline uses VRIK forward 16 and
above 23 temporarily. The runtime does not write global calibration. Restore
and check the user's original settings before the ordinary human return.

Check all six CME helpers after 350 ms of stable idle. Only the active player
rig requests a main-task update at a nominal 16 ms interval. Motion or combat
must retire the pose. Capture the actor position before, during and after
a short virtual left stick movement and compare the local CME thigh rotations.
An input acknowledgment alone does not establish gait. Call verify_rig_log on
the fresh CLAWDistribution log and require complete angle, wrist slot, alias
and marker restoration. Check both body families, NPC isolation, contacts
and real headset clearance separately before publication.

* [Hand and stance replay](components/vr-body/player_pose_readback.py)
  takes one CLAW-0140-LIFECYCLE.json. Hold 0°, 60°, 60° with only the left
  controller raised 0.16 m, 60° with only the right raised, 75°, then 88°.
  Restore both controllers to baseline between steps. Keep the same virtual
  tracking origin and test at 77 game units per metre. Record the wand nodes,
  weighted wrists, thighs, calves and feet from World Observer under each
  trial-*-limbs sample. Verify the two held OpenVR mirror pairs independently.
* [Colour replay](components/vr-body/player_colour_contrast.py) takes three
  lifecycle captures in order. Use the reference female Nord, then only skin
  tint 000EB616, then only hair 000A0431. The initial hair is 000A042F.
  Capture the rendered human colours before and after each input change.
  Keep weight 50, Belly 0.8 and Breasts 0.45. Record the two active wolf
  surface audits with a blank override. This checks diffuse selection
  for this fixture, not the entire palette or pixels on the hidden head.

Both tools read captures without connecting to the game. Pair a result with
the runner exit status, VFS pins and restoration receipt.

### RC body motion and two-wolf ownership

The [paired scenes](resources/inspection/vr-addon/paired-routing) run independently.
Copy the scene files beside the disposable test harness and its local signed-off
STAGED-INPUTS.json. No profile or save data belongs in this repository.

* On the female 3BA camera fixture, call gait.move_trial with the owned diagnostic,
  the public controller-frame copier and the controller publisher that requires
  current driver ownership and acknowledgment. Use direct movement with quick
  teleport disabled in the disposable profile. Observe a neutral pose, two samples
  of left Vive north pressed and touched, then restore input and observe the
  stationary body. Run player_pose_readback.gait on the resulting measurements.
  A touched-only sample is a negative control for travel in this setup.
* On the male HIMBO scene, use the tail-only core, the male legacy mesh,
  DynamicHDT, and the test_CLAW VR CBPC Contact Fixture actor base 0x800.
  Run tail_role.verified_tail_configs before launch. Call tail_role.measure
  after observing the player's Beast Form and tail_role.returned after human
  reversion. Require the same two loaded identities, independent Body32 entries,
  an active tail on the NPC, no player FSMP and a disabled disposable NPC.
  The XML registration and console output cannot establish solver motion.
