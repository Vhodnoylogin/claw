# CLAW VR inspection

## 0.15.0

For the RC4 installation, see the [VR trial matrix](beast-view-rc4.json)
and [interpretation](../../../../../docs/tests/release-0.15.0-rc4.md).
The matrix includes unsuccessful attempts and separate RC3 controls.
Its camera and surface columns use engine units. A near hold uses the
chest receiver as the target. Other receivers can fire during far holds.

The [release candidate measurements](registration-015.json) identify the
archives, provider, input hashes, runs and controls. Use the
[registration checks](../../../README.md) to interpret a reserved slot
after returning to human form. Validate callback delivery separately.

In `20261229-123359-4f9ed1`, the female player was already in
`WerewolfBeastRace` when the forward mirror view showed no paws.
At 25° down both paws appeared. The three sampled banks (forward,
down, level) each held 108 regions. A clear forward view alone cannot
distinguish human from werewolf or establish that contacts are active.

The `textureAudit` section covers the named texture paths of the meshes
in the test profiles. The female human 3BA fixture initially lacked four
auxiliary body maps. The repeat used 12 CBBE and four 3BA files in the
private profile. Compare `textureControl` with its reference run. The script
and previous file checks were unchanged. A verified texture path establishes
file availability only. FaceGen, lighting and rendered detail need visual
inspection. The human textures are not part of the CLAW archives.

In that repeat (`20261229-140006-f8d6c8`), the chest counts for the five
holds were 0, 3, 0, 3 and 0. Across 11 overlapping observations, all 331
callback sequence numbers were accounted for. The contact bank returned
to 108 after closing the Journal. A later `refused` entry with reason
`offer` occurred 90 ms after the player rig was released. The offer check
in `beginContactTransfer` stopped that update before dispatch to CBPC.
All 24 return samples matched the human body.

The [field of view comparison](sightline/torso-fur-015.md) covers both
eyes and the female torso fix. [Loading and re-entry](contacts-load-015.json)
records the two failing builds, the original human saves tested in a
fresh process and the same-session comparisons for both player bodies.
Check the input hashes before comparing these trials with a new archive.

The [directional sweep](sweep-015.json) compares both eyes at eight
holds on two bodies. Use [the capture procedure](../../../README.md#timed-directional-sweep)
to repeat the comparison. Low near-clip settings leave a dark shape in
front of the female body in this fixture. The data cannot identify which
triangles produced it.

The [contact results](contacts-reach-015.json) include virtual Vive
calibration, the two player plans and the separate NPC check. To repeat a
[player probe](../../../README.md#player-reach), start with
`protocol.calibration`, then use `female.plan` with slot 15 or `male.plan`
with slot 13 in the same setup. Each directed run has two near holds and
three releases. The right controller is the only commanded change.

| Chest events in the final second | Far | Near | Far | Near | Far |
| --- | ---: | ---: | ---: | ---: | ---: |
| Female, diagnostic and ordinary | 0 | 2 | 0 | 2 | 0 |
| Male, diagnostic and ordinary | 0 | 3 | 0 | 3 | 0 |

CBPC can report more than one event during one continuous hold. Counts
are observations. Passing requires presence and absence at the expected
times. Other receivers, including the forearms, can still fire. Only
the diagnostic run measures receiver frames and compares both listeners.
For the NPC, all 112 sampled vertices matched before skinning. Only
50 had every live bone transform needed for the CPU pose comparison.

### Hit effects during Beast Form

The [impact scenario](../../../components/vr-body/player_impacts.py)
reproduces the 64-geometry boundary. Generate the scenario outside MO2
with `--realm` pointing at the pinned female Realm fixture and `--output`
pointing at a new JSON file. Run it only with the private new-game VR
test profile, save custody, VRIK 16/23/13, Contacts, the contact readback
and Geometry VR 1.1.2 with Autotest 0.6.2. Verify the Realm plugin SHA-256 and full slot 0A in
the actual test profile. This changes two NPCs, their positions and the
player's health in the disposable world. Discard the world on exit.

Use the managed result to check the config, winning files, exact generated
scenario, process identity, save custody and restoration. With the same
`player_run.player_records` observations as for an ordinary player test,
call `player_impacts.score(sample, returned)`. The first callback returns
the Geometry result by step name. The second returns the Papyrus value
by step name. The scene needs an actual hit and enough simultaneous marks
to exceed 64 shapes. A completed sequence alone does not qualify it.

The observer lists triangle meshes. The actor model collects all geometry
and excludes only typed skinned decals with the engine name. Both counts
are taken independently. Check the actor, 21 body shapes, contact generation,
rig release and 24 human samples. Record extra hit marks on the human
separately. Keep the exact comparison for ordinary player trials.

## Historical 0.5.0 inspection scene

For the 0.14.0-core camera issue use the [sightline controls](sightline/README.md)
to distinguish supplemental fur, the body, the separate chest, and the skeleton.

[Scene inputs](scene.json) define the operator checkpoints and the controlled
profile changes for this nonshipping inspection. They are consumed as a run
sheet. The existing runners cover the listed individual diagnostic arms.

- [Stationary collider showcase](collider-showcase/README.md) displays the fixed
  male specimen's fitted collider bank while both hands remain tracked.
- [Player mirrors](player-mirror/README.md) provides separate HIMBO and 3BA
  variants with the same pronounced body morphs on the player and both fixtures.
- [Isolated own-chest receiver](player-chest-receiver-0140.json) prepares the
  same 3BA contact case with an unweighted child of Spine2. Run the separate
  [stage command](../../../../../claw/test/components/contact-profiles/stage_player_chest_receiver.py)
  on the retained config, fit, skeleton and palette inputs.

The [private nose scene](collider-showcase/npc-private-right-nose-0140.json)
checks the right virtual hand against a separate zero-motion nose receiver.

For the stock CBPC callback diagnostic, use the five `stockCallbackDiagnostic`
holds in the scene. Keep one right-wand source, one affected receiver and no
initial target shape. Attach and remove the same capsule index and seal the
owned player's raw events. Require callbacks naming `CLAWContactChestReceiver`
in both attached near holds and silence in the other three holds. This tests
the isolated configuration. The live registration, updated node identity
and production collider bank have separate acceptance checks.

For the receiver acceptance test, apply [the checkpoint verifier](../../../../../claw/test/components/contact-profiles/verify_player_chest_receiver.py)
to each accepted `owned-snapshot-v2` reply before Arm and before Seal. Feed it
the independent process/Body32 ownership and effective VFS winners, including the
reviewed body NIF and TRI pins. The `chestReceiver` payload must distinguish
the registered bind target from a provider-observed update write. Record the
same registration identity on both paths and an advancing provider write
sequence. Its opaque object identities must be comparable to the matching
Body32 palette census.
Keep the sampling steps before Arm and after the detached hold before Seal.
Measure the world pose of the receiver CBPC actually updates in each hold.
Use an ordinary scene pose only if independent evidence identifies it as the
same receiver object. Attach the capsule to `CLAWContactChestReceiver` and
use the isolated right virtual wand. After verifying the five hold windows
and the attachment acknowledgements, pass the windows and sealed callbacks
to `score_contact_window`. It checks the new receiver in the callback payload
and retains Spine2 as the independent skinned Body32 attachment witness.

Autotest `7e8b17f` can match a typed extension's subject to its frozen request
and guard the separate polling reads of the wolf race and natural human return.
The CBPC-specific producer and its admitted snapshot mapping are still required.

Run both review scenes in separate disposable games in `QASmoke`. Their shared
[room setup](test_room.py) verifies the published Dragonborn marker and moves
the owned player to the fixed viewing position after a normal New Game. The
other diagnostic arms below retain their original Realm of Lorkhan layout.

## Prepare one disposable TEST VR session

1. Use the dedicated TEST VR instance and the current `CLAW VR` source. Assign a
   fresh copied profile to each independent case. Use `New Game` in the pinned
   Realm of Lorkhan setup. Verify the live cell editor ID, the player reference
   `0x14`, base `0x7`, sex and owner handle. `0x0A01A5C6` is the observed cell form
   in the retained load order. Freeze the first stable standing root in that
   cell as the room anchor. Use that floor position and neutral HMD and hands
   for all comparisons. Re-measure the available reach at run time.
2. Pin Skyrim VR, SKSEVR, RaceMenu VR/SKEE, XP32, the installed core ZIP and DLL,
   the exact body candidate, both TRI families, the MO2 load order and the
   controlled overlays. Build and read back the package against the selected
   core archive. Obtain visible textures from the official installed Elegant
   files. The existing TEST VR Randomized 4K reference has ten PlayerOnly base
   and 100 Randomized textures with the Coop plugin inactive. Reconcile the
   actual winners after every profile change. [VR body builder](../../../../../claw%20vr/src/components/vr-body/README.md)
3. Before starting, use Morphbench on the same NIF, TRI, skeleton, collision
   configuration and optional motion XML. Retain the target bones, slot
   geometry, selected morphs, rig version and positions. For virtual tracking,
   verify the admitted driver and neutral head/left/right readback. For manual
   use, verify headset output and safe standing reach before transformation.
   Record the mapped collector DLLs separately from optional gameplay providers.
4. Keep the historical profiles, fixture captures and source saves immutable.
   The current owned profile supplies the runtime FormIDs and process identity.
   Retain the current run's roster, VFS pins and native log even if the subject
   aborts before a checkpoint.

## Same-character human and wolf checkpoints

For the current 0.14 resources use `avatar_torso.py --layout split-chest-0140`
when preparing the offline torso observation plan. This selects the visible
`body_CLAWChest` and verifies that the first-person `head` is file-hidden.
The historical native torso capture observes the old `head` torso. It cannot
supply a clearance measurement for the split chest. Keep any future native
torso distance separate from what is visible in the two headset views.

Use a fresh male Nord reference for the existing automated Body32 arm. The female
Nord reference and the HIMBO/CBBE weight-70 contrasts in `scene.json` need fresh
admitted operator runs. Before each cast, capture the actual human body family,
weight, human morphs, face traits, hair and skin that the selected matrix reads.
Evaluate the expected named wolf outputs from the exact installed matrix. Pick a
normal human morph with a nonzero output on that build, such as a HIMBO body
channel or a CBBE breast channel. Retain the chosen input and expected result.
Use this human-origin case to verify mapping. Use separately staged test-key
changes to isolate collider refit.

| Checkpoint | Record and inspect |
| --- | --- |
| Human baseline | Standing pose, race, sex and weight. Look down and confirm ordinary hands in the headset. Record the active and buffered views, current materials, source traits and effective human values. |
| Ordinary transformation | Wait for the Companions initializer to reach stage 1 and run. Use the ordinary Beast Form power once. Wait for the wolf race and for both startup effects to clear. Confirm the same actor and a valid CLAW target. |
| Body in headset | At the same standing anchor, look down at hands, chest, torso and legs, then turn the head left and right. Check camera clearance, consistent hand tracking and visible material. Capture native route, model, geometry ownership and cull separately from the operator's headset result. |
| Wolf morphs and coat | Read the loaded NIF/TRI route and actual named wolf values. Compare with the frozen expectation from the human baseline. Recheck after a model refresh or reroute. Record body/head material binding and outcome after dwell alongside the headset observation. |
| Contacts and motion | Verify the selected arm below. Repeat supported contact checks with each tracked hand. Record exact missing axes, bones, views, or reach separately. |
| Human return | Let the ordinary transformation end without `SetRace`. The stock `PlayerWerewolfQuest` starts with a 150-second duration. Keep the world unpaused and budget separately for transformation, expiry and human post-effects. Verify the original human race, gear and body route, cleared wolf morphs, and loss of any enabled contact and FSMP registrations. Record game exit, collection and exact profile restoration. |

Use the same neutral placement and field of view for both body settings. Run the
separate save/load case only after the no-save lifecycle passes in a disposable
save directory. Recheck the actor and model after loading the owned save.

## Provider and installer controls

Prepare the `core-control` and `static-body` arms first. Then isolate contact and
tail motion in separate profiles. Use the combined arm after both individual
paths are qualified. Test Off with the applicable provider loaded to distinguish
the option from provider absence. Also record launch/body availability when an
optional provider is absent. The existing core **None** choice suppresses core
motion during the initial isolated VR arms. Pin any final add-on switch and its
actual installed payload before running it. The 0.5.0 target keeps optional FSMP
on the five tail links and tests ear, muzzle and chest interaction through
contact. Historical XML with ear or breast motion is its own control.

| VRIK | HIGGS | Retained evidence and next check |
| --- | --- | --- |
| Off | Off | `20261124-175324-4213ef` completed ordinary Beast Form and the world diagnostic on core 0.11.0. Use this arm as the fallback control. |
| On | Off | `20261124-180301-0e5e1e` completed the core diagnostic. `20261124-181745-0ebb2c` loaded the actual male fixed-profile 0.5.0 body in the world and verified the same nonzero `CLAWTorsoGirth` value from both CLAW and RaceMenu. `20261124-182546-bad57d` repeated the body check and passed natural expiry and morph cleanup for the same actor. |
| On | On | `20261124-180753-e45674` completed the core diagnostic with both providers loaded. Check HIGGS hand contacts and headset visibility separately. |
| Off | On | `20261124-180514-37822d` completed the core diagnostic with HIGGS alone. Qualify add-on body and hands separately. |

All four core runs covered the player world graph. The exact body runs reported
an unloaded first-person armor graph. Headset presentation, applied vertex
displacement and the female transformation lifecycle remain open.

An absent HIGGS callback leaves the post-HIGGS collector unavailable. Use the
admitted topology and ordinary World Observer for the fallback path. Keep the
observed fallback scope separate from qualified body display, solver contacts
and optional HIGGS functionality. PLANCK is outside this scene's provider matrix.

## Contact checkpoints

- Keep the head and opposite controller steady while the tracked hand approaches
  each named region. Use the actual latched bone transform to project the
  fitted bank into the room. Calibrate the wand offset using the staged source
  sphere. The reference uses local center `[0,-6,-2]` and radius 3 game units
  for the left wand. Use the actual configured right-hand geometry for the
  mirrored check.
- Use unattached, near, far, near again and detached holds. In the isolated
  stock CBPC reference, seek at least 0.75 GU clearance or overlap and score the
  exact actor/bone event in the corresponding hold. Verify silence in the
  unattached, far and detached holds. The installed body and collider bank must
  remain attached to the same actor. Return to neutral after each target.
- For the refit arm keep the same controller pose over neutral, morphed and
  restored inputs. Keep the three witnessed effective TRI samples, their
  matching full native ACK banks and the independently observed hand pose.
  Compare signed clearances of the complete tested bone bank at the same
  observed transform. Retain the event window and cleanup. A provider's
  bone-level callback identifies the group. The signed gap and operator note
  identify the specific surface tested.
- `scene.json` lists exact reference slots for both ears, muzzle, upper chest,
  female breast and tail. The existing equipped automated control covers the
  first left ear bone and `TailBone02`. Right ear, muzzle, upper chest, female
  breast and the right-hand counterpart need their own isolated collector or
  explicit operator observation; keep the latter labeled manual. Previous
  stock-player left-ear attempts reached the world model, then refused the
  contact hold because the target skin bone could not be matched to its live
  palette. Establish that match before using scope-specific contact assertions.

## Reuse and report

- [Split Body32 probe](../../../components/vr-body/probe_player_dispatch.py)
  is called by an existing admitted executor session. It casts Beast Form,
  records stock/equipped/restored topology and retires the temporary outfit.
  It currently expects the male reference in the pinned Realm cell. Use the
  [paired replay](../../../components/vr-body/verify_dispatch_markers.py)
  for a schema-8 capture plus independently resolved fixture forms. Use the
  [Hands33 scorer](../../../components/vr-body/hands33_readback.py) for its
  distinct older diagnostic. Its raw inputs are human, stock wolf, equipped
  wolf and restored wolf.
- [Waypoint retargeting](../../../../../claw/test/components/contact-profiles/retarget_player_contact.py),
  [fixed equipped contact replay](../../../../../claw/test/components/contact-profiles/verify_player_contact.py),
  [morph-refit replay](../../../../../claw/test/components/contact-profiles/verify_player_morph_contact.py)
  and [NPC tail preparation](../../../../../claw/test/components/contact-profiles/tail-refit-preparation.md)
  have separate exact input contracts. Reuse the appropriate arm. Use the
  [native FSMP guide](../../../../../claw/test/python/integration/fsmp_probe.md) to keep
  skin attachment, provider registration and movement evidence distinct.
- Reuse setup from archived Builds packets `claw-vr-ear-palette-20261124/human-firstperson-control/PLAN.json`,
  `claw-vr-ear-palette-20261124/wolf-hands33-live/PLAN.json` and
  `claw-vr-body32-vrik-split-20261124/run-01/PLAN.json`. Preserve their inputs
  as references. Re-pin the current profile, game, assets, providers and
  fixture before starting a fresh disposable session in TEST VR.
- The executor's success means the collector finished. The task verdict still
  comes from the stated checkpoint. Save topology, transforms, fitted ACK,
  callbacks, material observations and headset notes with the owned run ID.
  Compare the exact Morphbench evidence. Retain the Morphbench, MO2 Bridge and
  Autotest records in separate local collections outside Git for batch handoff
  when requested.
