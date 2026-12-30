# CLAW VR inspection scenes

The [scene catalogue](resources/inspection/vr-addon/README.md) lists the existing fixtures.
Keep live profiles, saves, captures and measurement output outside this repository.

For images of human characters, follow the
[SE and VR screenshot guidance](../../docs/core/release-workflow.md#page-and-file-publication).

## Offline inputs

Run `python -B development/tools/build/build.py test-vr` from the checkout.
To include the file-backed cases, set these variables for this process.

| Variable | Input |
| --- | --- |
| `CLAW_VR_COMPONENT_ROOT` | Built directory with `resources`, `install-manifest.json` and `build-report.json` |
| `CLAW_VR_COMPONENT_PYNIFLY`, `CLAW_VR_COMPONENT_MORPHBENCH` | The same release's `launcher/vendor/io_scene_nifly` and `app` |
| `CLAW_VR_SOURCE_BODY` | For a split core, the static installation's `Meshes/Actors/WerewolfBeast/Character Assets` |
| `CLAW_HANDS33_BASELINE` | Archived human and stock hand controls |
| `CLAW_VR_PLAYER_ARMOR_ROOT`, `CLAW_VR_PLAYER_WORLD_EAR_ROOT` | Historical armor and ear fixtures, each with its matching test plugin and ZIP |

Keep the historical outfits paired with their original component. To test
the current split separately, point the first four variables at its inputs
and run `python -B -m unittest discover -s "development/claw vr/test/components/vr-body" -p test_component.py`.
The source hashes must match the static selection with both SE motion options off.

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

### Stock CBPC and diagnostic comparison

The [first 0.15.0 results](resources/inspection/vr-addon/contacts-015.json)
cover controlled NPC contacts and the initial player registration and
reversion tests. The separate [player reach](#player-reach) requires a
callback on the transformed player.
The player test inspects both compositor mirrors after each pose settles.
An OpenVR pose change can precede the image update, even when the tracked
pose is stable. Exclude the first pair after each change of direction.

For each eye separately, retain the two later holds at forward 10/17,
down 9/16 and level 8/14. Check the game identity, hold boundaries,
tracking matrices and PNG hashes before using the images. Call
`visibility_optics.held_comparison` on the original 2748 × 2880 images
with the level landmark features, a same-sex no-contact reference from
forward 17 or down 16, the trial image and the pitch (0 or 25).
The level landmark for the 0.15.0 study is the male reference at forward
17. The function checks the actual vertical image shift independently
of the headset data. OpenCV compares 96-pixel tiles with 30 pixels of
search margin. Report untextured tiles separately. A changed sky,
exposure or moving NPC can also reduce the score. Inspect the full pair.

For the lower-edge fur comparison, use one unobstructed male control for
both player profiles. This measures the visible background at a fixed
location. Use a same-sex control to isolate the contact overlay itself.
Place the verified `Tools/CLAW/eyes/frames` on `PYTHONPATH` for its
`held_eye_pair.eye_files` reader. Run the following from this directory
after `player_run.py` checks the run and the control.

```text
python -B components/vr-body/visibility_optics.py TRIAL CONTROL --holds
```

Each trial directory contains the original scenario, managed result and
`eyes-<hold>` directories. Capture only within the matching managed
session using the external OpenVR mirror reader with the attested runtime,
process ID, creation time and executable path. Record the triggering
Geometry step index in `first`, its producer frame in `frame`, the last
completed step in `last` and the reader's decoded pair in `eyes` in
`verified.json` beside the PNGs. Never infer a rendered frame ID from the
Geometry step. Compare both eyes before removing the temporary trial.

During the owned run, use `visibility_optics.record_hold(directory, run,
name, capture, eye_files)` once per settled trigger. The capture callback
receives the attested OpenVR runtime, game identity and a new output path.
Run the checked external reader with those arguments in the order
`RUNTIME PID BIRTH GAME_EXE OUTPUT` and raise on failure. The caller
owns the session. The helper never launches a game or opens a queue ticket.
Warm up on an earlier inventory in the same world. A blank image or a
timing error there is inconclusive. Keep it out of the six scored pairs.
If a required pair is missing, repeat the scenario for the visual check.

The cold-load series hit `DXGI_ERROR_WAS_STILL_DRAWING` on the staging
texture. One earlier compositor sample also lacked a valid HMD pose.
To reproduce the repeat, use a private copy of the CLAW mirror reader
with `mirror_capture.cpp` SHA-256
`6990ca05a939f41a57a3f68e67e59f786e9bbd3475ea2632b1236d780df359d1`.
Apply [the bounded wait](components/vr-body/mirror-wait.patch) there with
`git -c core.autocrlf=false apply PATH_TO_PATCH`. Keep the original LF line
endings and build for x64 with the original CMake file. The SHA-256 of the new source
is `c6c494fd422115bbfb136afbdfcc91dc7dc052343c1fd7c53ef125249572831d`.
The map timeout is 650 ms per eye. If the initial compositor sample has
no tracking, wait up to 250 ms for a tracked frame with both a newer
index and a later timestamp. Every ownership and clock check stays
active. All four recorded poses must still pass. Never replace a missing
eye with a later capture. Check the three PNGs from `--self-test` and
the four `--self-test-rejection` cases against the original reader.

### Timed directional sweep

Use `--sweep` on both `vr-player-scene` and `check-vr-player` for a
fresh Realm of Lorkhan transformation. Use the same contact option
as in the installed profile. This run uses neither a save nor a reach
plan. Keep both hands still. The driver adds five holds between the
usual downward view and the final return to level.

Extend capture to `visibility_optics.SWEEP_HOLDS`. Warm up on inventory
1 of each additional direction and take both measured pairs at 10 and
17. After a normal exit, verify all 181 body inventories and read
`held_pairs(directory, eye_files, sweep=True)`. Expect 16 verified pairs.
Compare yaw as well as pitch against the requested head matrix. Review
each side separately for interior faces and clipping. Only ordinary
level and 25° down views have a calibrated pitch shift here.

To quantify the two steeper views, run `visibility_optics.py RUN REFERENCE
--deep-holds` with two verified sweeps of the same body. Compare each
eye with the other settled time at the same angle in the reference.
Each 96 × 96 patch starts on a 12 × 8 grid at x=798 and y=960 or 1728.
Require the feature displacement below 30 pixels on both axes.
Exclude uniform reference patches. Even a reference compared to itself
can show movement between the two times. A difference can be a normal
change in how much of the character's legs are visible.

For the reversible view, pass `--beast-view` to both commands. Use
the stock human settings, including body size 1, distances 10 and 13,
player height 4, VR scale 70 and no height lock. Take one reading per
setting on the human, in Beast Form and after return. Expect size 1.10,
distances 16 and 23 and a height lock only on the active wolf. Check
the underlying INI separately. The reader never writes VRIK settings.
The stored values alone cannot establish visibility or comfort.

For the two Vanilla installer choices, pass `--vanilla` to both commands.
Check the default weight-based family without rebinding or refreshing the
player. Match the two stock shapes from Skyrim VR's `Skyrim - Meshes0.bsa`
at their original vertex and triangle counts. Require the complete human
inventory to settle after reversion. Only the save/load test sets a separate
RaceMenu key as a persistence marker.

For the paired VR view tests, use `--vanilla --guard-player --realm-spot remote`
with the stock human body. Give both scripts `--sweep --camera-samples` for
eight holds or `--sweep --camera-chest` for five holds plus the CPU geometry.
Pass `--beast-view` for RC4 and `--baseline-view` for RC3. The chest replay
also needs `--morphbench-root <root/Morphbench>` on `player_run.py`. Use
the MorphBench 0.11.0 Python environment and the installed VFS winners.

Each camera pair brackets one actor inventory. Reject unstable pairs,
require at least one retained sample per hold and compare the camera
midpoint to the posed triangles. Require identical CPU streams at both
ends of the sweep and a complete pose for the weighted bones. The forward
component runs from the nearest point to the camera along the actor's
heading. The vertical component uses world Z. The unsigned distance
covers the three selected chest surfaces. It cannot establish visibility
or clearance at either eye.

For a female chest sweep, add `--chest-ancestry` to both scripts to
include the P1 chain and nearby branches before, during and after the
transformation. The 32 exact names fit one Geometry inventory. Compare
the same actor, handle, epoch, perspective, paths and parents throughout.

If a required weighted bone is unavailable, the normal replay rejects the
pose. For diagnosis only, pass `--chest-coverage-only` to `player_run.py`.
It validates both CPU streams against the NIF, counts vertices with every
positive influence present and counts faces with three supported corners.
It reports the original unresolved slots independently of later inventory
matches. It emits no distances. Never fill the gaps with a cached palette,
rest pose or redistributed weights.

With Contacts, also run `--journal-stress` and `--reload after` separately.
Use `--contacts --registration` on the scene generator and `--registration`
on the matching Contacts verifier input to read the first twelve samples.
Watch for a contiguous full bank with a stable generation. A queued menu
change requires a separate read confirming the new menu before the probe.
Require the human calibration inside each journal and after loading, and
the temporary fit on each return to the wolf. Check the contact bank
independently of the view. With `--sweep` and `--beast-view`, the two
values in `--expect-view` describe the human calibration.

To exercise the VRIK writer, use `--journal-save-vrik --guard-player
--beast-view` with Contacts. Install the original VRIK archive into a
separate disposable entry. Check that the INIs are independent files,
include them in Autotest `extra_files` and put that entry's `vrik.ini`
first in `collected_files`. The test calls `VrikSaveSettings` once between
two open-Journal observations. Check the collected values against the
human readings. Independently verify a fresh write between the adjacent
step timestamps, the collected file hash and restoration of both entries.
VRIK 0.8.8 exposes the height lock at runtime only. This exercise covers
the writer and leaves the actual MCM controls untested.

To test first installation on an existing female Nord, use two processes.

1. Run `player_scene.py female scene.json --prepare-nord` in a disposable
   new game with the CLAW packages and test reader absent. Pin every
   absence in `preinstall_nord.ABSENT`. Verify the source with
   `preinstall_nord.py managed.json female` and save its JSON as the pin.
2. Copy only the verified ESS/SKSE pair to `fixture_dir`. Install CLAW,
   VR Body and the chosen dependencies. Pass `--vanilla --guard-player
   --reload preinstall --fixture pin.json` to both the generator and
   verifier. Verify the initial load, race, sex and unseeded input.
   For Body alone use `--beast-view --sweep --camera-chest` with the
   replay inputs above. For Contacts install its overlay, add
   `--contacts` to the scene generator and check that the initial bank
   is empty. Never add the test reader to the Body-only profile.

The VRIK welcome dialog can block fixture startup on Autotest 0.6.4.
Keep the blocked attempt separate. For a returning-player test, use a
private VRIK installation with the INI written by VRIK on the first load.
Verify the calibration, record the generated hash and pin the new provider.
Do not accept an unknown modal or change a shared INI.

This checks activation on an existing save. Character creation with CLAW
already active is a separate case. Changing sex after CLAW has bound the
player cannot stand in for either path.

For a historical fixed calibration, pass `--expect-view 16 23` to
both commands. Change only the private profile's INI before launch.
This option reads back the two distances on the human, in Beast Form
and after reversion. It never writes a VRIK setting. Exclude a sweep
when the actor root moves by 0.01 GU or more in this fixed scene.
Allow the driver to renew an unexpired hold with the same owner and
command. Verify the updated sequence and time as well as the resulting
tracked pose.

If a checkpoint is temporarily unavailable, `record_hold` retries
reading its state for up to four 10 ms intervals. A malformed record,
changed player world or missed capture still invalidates the hold.
The reader never retakes a picture to fill an earlier gap.
See [the comparison and exclusions](resources/inspection/vr-addon/sweep-015.json).

### Isolated NPC control

1. Use the [two-creature fixture](../../docs/tests/creature-motion.md)
   and its resolved VR scenario with the real werewolf shape and path.
   Keep the test-only reader and the 1.0.0 CBPC observer in the temporary
   profile. The observer has to match the installed VR provider.
2. Call `contact_scene.scenario(creatures, master, neutral)` with that plan,
   the text of `CBPCMasterConfig_CLAWVRContacts.txt` and the neutral
   controller frame from `next(player_scene.gaze(0, 2))['args']['frame']`.
   This moves only the disposable werewolf reference 0x901, without
   pushing either actor. The positions in the script are for a virtual Vive
   in this room. Recalibrate using a separate run if the scene changes.
   Confirm the current load index for `test_CLAW_CreatureMotion.esp`.
   Keep the `GetFormFromFile` assertion ahead of `PositionWitness`. The
   local ID is `0x901` and the full ID depends on the load order.
   For measured poses use the optional keyword argument
   `observe_holds=True`. It adds a tracked-device sample after each of the
   seven holds, just before the event read. For each label, check
   `player_run.tracked_pose` with the frame from the `<label> pose` command
   and the frame returned by `<label> observed`. Also check the final
   `end far` control. Omitting the keyword preserves the original plan.
3. Use the same command sequence twice. The only different pinned Data file
   should be the diagnostic and production builds of `CLAWDistribution.dll`.
   Check the actor, driver publication and acknowledgment for each movement,
   actual 3D, VFS winners, Papyrus responses and recovery in both runs.
4. Feed `autotest_geometry.extension_samples` for that actor and handle to
   `probe_windows.check_holds(samples, contact_scene.controls())`. The
   listener returns a cumulative sequence. The last second of each read
   must contain the expected event or be silent for a control. Count earlier
   events separately. A delayed callback after moving away is not a new hit.
5. On the diagnostic build alone, use `ContactWindows.stationary` to select
   holds by both hands before reading events. Compare the listener stream to
   the trace with `compare_callbacks` and replay all accepted slots against
   the same NIF, TRI and skeleton in MorphBench. Distinguish overlap with a
   specific slot from delivery to a node shared by several slots.

For the timed player scenario use `player_scene.py --contacts` with the
ordinary VR contacts build and the test reader. Preserve the reviewed player
mesh and alias. Update the expected skeleton, DLL, provider and overlay pins
from the inputs before dispatch. Set `installedProfile.playerContactCount`
from the matching player row of the compiled layout. The default scenario
uses no contact reader. The test reader retries only status 8 (busy), up
to 20 times with a 50 ms wait. It reports retries and rejects a change
of binding or generation. At least one status 4 must be observed in beast
form, even if all busy samples already have the expected number of slots.
An alias with status 10 after reversion reserves
indices for replacement. That count does not establish live human receivers.

For the optional load check, generate the player scenario with
`--contacts --reload` and verify it with `player_run.py --reload`.
Use `--reload before` on both commands for a new human save before the
first transformation. That case requires zero reserved slots on both
sides of the load and exactly one subsequent rig lease.
Use a fresh empty profile with local saves, `allow_owned_save_load`
and the `devbench-files` mapping pinned to the effective VR DevBench DLL.
Suppress the VRIK welcome prompt only in the isolated test overlay.
Keep the world guards between contact reads. A menu can emit pairs of
`WSActivateRollover` events each frame even without an open dialog.
In the launch control, 354 new events exceeded the 256-entry buffer in
9.7 seconds. Reject any gap before drawing conclusions about a load.
For `--reload after`, let the first transformation expire before saving.
On long virtual Vive trials, add `--move-hands` to the scene and
the checker. A controller that stays motionless for the whole first
cycle can enter SteamVR standby during the second. Once the saved
human has been verified, both hands move 15 cm outwards and back,
without pressing buttons. Check the two driver receipts and the actual
tracked positions against the starting pose before transforming again.
The option leaves all scored holds intact. It does not apply to fixtures.

The return of the Nord race can precede removal of the private wolf
receivers on either graph. In that interval the native observer suspends
publication immediately and defers the human event. The host checks both
graphs again before retaining the dormant reservation. Status 10 means
the old indices are reserved, not that contacts are still live. Require
all 95 or 108 at status 10. Never accept a partial ledger on a load.
For both cases, clear the test morph after saving, observe zero, then load
the owned ESS and SKSE pair. Verify that the same process restores the
input in a new world. Check the provider and the evidence envelope against
that world for each of the 93 geometry probes, including the human baseline
and return. Require a new live contact acknowledgment in beast form and a
complete return to human form. The first-use path starts with no reserved
indices. The second-use path must carry all previous reservations across
the load until a complete replacement is accepted.

To check an upgrade in a **new process**, keep the original test pair
until the second run finishes. Take `saveStem`, `essSha256` and `skseSha256`
from that owned save's receipt and put these three strings in a private
JSON object. Point Autotest's `fixture_dir` at the directory containing the
two verified files. Add `--fixture PIN.json` to the generator and checker
with the original `--reload before` or `--reload after` timing. Leave
`--contacts` on the generator. Use the new DLL and scripts with the same
model, profile and load order. The test reads the persisted input, family
and reservations before transforming. It never seeds the input or calls
Refresh during initialization. Verify the hashes of both original files
after the managed restoration.

### Player reach

Use a fresh, right-handed VR contacts profile. For Skyrim Autotest 0.6.2,
pin Autotest Geometry VR 1.1.2 and Autotest CBPC VR 1.0.0. Geometry
1.1.1 expects the retired `Autotest.cmd` and can fail to register its
provider even when SKSE loads the DLL. Reconnect the profile after
updating Geometry so the manifest and DLL hashes match the new provider.
Keep each hand test in a single world.
Run the following commands from the checkout, with one managed playthrough
between them. Supply the same plan to both commands.

```powershell
python -B development/tools/build/build.py vr-player-scene female $scenario --contacts --touch-plan $plan
python -B development/tools/build/build.py check-vr-player $managed $reference --touch-plan $plan
```

To test the same reaches after restarting the game, add `--fixture PIN.json`
and the corresponding `--reload before` or `--reload after` to both commands.
Use the matching profile and save pair described above. Require the saved
human inputs and receiver state before the cast. Reuse the five holds and
check actual events on the newly transformed body. A complete reservation
in the save cannot establish that these contacts still work. Do not load a
second world during the hand test.

For calibration, the JSON plan contains only `positions`, a list of
right controller XYZ triples in virtual Vive metres. Compare the tracked
poses and the observed wand centres with the current receiver frames.
Use the diagnostic DLL for this measurement. Replay the accepted capsules
in MorphBench. A calibration makes no assertion of contact.

Before the comparison, choose one torso `receiver` and write it into the
plan. Alternate two fixed positions in the order far, near, far, near,
far. Use the identical generated scenario with the diagnostic and ordinary
DLLs. The virtual left hand stays fixed. HMD and controller matrices must
match the command at both ends of each hold. Both controllers stay neutral.
The verifier checks that contact registration retains its generation and
count, then checks the return to the starting pose and human form.

Only score the last second of each window. Both near windows require
the declared node and a matching event for the player's sex. All three
far windows must be silent at that node. Other nodes remain in the
report. Movement between windows can trigger separate events. CBPC does
not identify which controller, finger or capsule produced a callback.
Delivery alone cannot establish a force, surface deformation or haptic output.

The player's hands and forearms can generate events even in the far
position. Autotest CBPC 1.0.0 retains the latest 128 events. A full
buffer can report `partial` after it overwrites entries already read.
Reconstruct the sequence through `callback_batches` in order, starting
with the empty armed sample. Require the same actor and start time,
monotonic end times and sequence numbers, and no unattributed events
or contention losses. Each rollover must retain at least one event
from the previous observation. Compare every field of the overlap.

For a busy player scene add `"sampleAfterMove": true` to the touch plan.
This reads the same listener once more after each confirmed controller
move. Keep both samples in the sequence check and the total. Score only
the last second of the final sample, requiring at least one full second
after the transition read. A burst within one frame may still overflow
the listener. Discard incomplete measurements and repeat the whole run.

Accept a partial player sample only when `dropped` equals
`sequence - 128` and all displaced events were already observed.
Use the last sequence number for the total. The status of each
individual observation remains unchanged. Any real gap, invalid
payload or inconsistent overlap invalidates the comparison.
The short NPC control still requires zero drops in every sample.

For the diagnostic DLL, add the managed session, the same reference and
plan, and the chosen slot to the MorphBench replay. Use the actual
CLAWDistribution.log under that run's evidence directory. Supply fresh
output paths for each replay.

```powershell
python -B development/tools/build/build.py replay-vr-contacts `
  --core $core --body $body --plan $layout --pynifly $pynifly `
  --morphbench $app --trace $trace --out $output `
  --player-reach $managed $reference $plan $slot
```

The `player.diagnostic` section of report.json compares every recorded
CLAW event in the observation interval against the second listener. The
position check uses the measured controller centre and current receiver
frame. A negative slot gap means overlap. Calibration reports distances
without requiring a particular response. For directed probes require
0.75 GU of overlap at the chosen slot with the right wand in both near
holds. Keep that wand clear of every slot of the node during releases
and the left wand clear of the entire node throughout each hold by the
same margin. Other nodes may fire. Use `check-vr-player` alone for the
ordinary binary, which has no pose trace.

For a calibration replay supply four affinely independent poses and at
least one control. We used a fifth pose and then repeated the first.
The replay maps the commanded XYZ in metres to the observed right wand
sphere centre in game units. It then inverts the map at the median of
the live slot midpoints. Check `player.diagnostic.calibration.controlErrorsGU`
on the unused poses before choosing `rightMetres` for the near position.
Recalibrate after changing body, tracking origin, controller setup or scene.

### When the player has no contact areas

In `20261228-095608-55d1d0` the ordinary DLL offered 78 full snapshots.
All three beast checks reported status 5 and zero slots. The host was
active with the same actor generation throughout. The repeated session
`20261228-100922-ae0096` accepted 108 with the same scenario and pins.
Both closed normally. Keep the failed sample separate.

#### Timing of the initial scan

The optional VR overlay handles two different failures. CBPC can discover
the player's race while the old root is still loaded. It can also finish
discovery several seconds after the new body becomes available.

The matched diagnostic pair used the same 340 steps, vanilla power and
92 VFS checks. Only `CLAWDistribution.dll` changed. A temporary probe
in the private test build sampled the scan countdown and creature flag
using the symbols of the installed CBPC 1.7.2 VR build. The clock did
not write to the provider or inspect its actor tables.

| Run | Flag before new skeleton | Declined calls | Registered player areas | Chest callbacks in five holds |
| --- | ---: | ---: | ---: | --- |
| 20261228-222157-a3dbd7 | 159 ms | 221 | 0 | 0, 0, 0, 0, 0 |
| 20261228-223114-f53800 | 163 ms | 0 | 108 | 0, 2, 0, 2, 0 |

The first run still delivered 41 unrelated callbacks. A single public
collision refresh on the player did not recover any of the missing areas.
In the second run, MorphBench checked all 119 acknowledged poses. Compare
the player's actual root and receiver parents separately from that clock.
The original failure had no such clock, so its exact scan timing is unknown.

During the vanilla self-effect `00092C45`, the active overlay prepares
only the generated player receiver names on one unweighted branch of the
outgoing third-person graph. The pose adapter requires the real anatomical
parents. The temporary branch cannot qualify a pose or authorize appends.
CLAW retires it on root or session loss, or after a ten-second timeout
for interrupted casts. A pause renews that timeout. The production overlay
uses the public game event and the normal actor checks. It never reads
CBPC private data or requests a global reload. A custom transformation
that skips this effect only has the ordinary registration and retry path.

#### Short provider delays

In a diagnostic repeat (`20261228-125201-8f85b1`) CBPC explicitly
declined all 27 placements in the first group on a live player. A new
snapshot in the same world succeeded. The original sample had no per-call
trace. Status 5 with an empty ledger also follows a successful rollback
after a partial refusal. It cannot identify which of these occurred.

On a fresh full registration with no reservations, only a boolean false
on placement permits retry. Keep the ticket and every confirmed slot.
Try a single declined slot after 125, 250, 500 and 1000 ms, within a
budget of 80 deferred polls across the whole ticket. Recheck the owner,
generation, claim and current third-person root at every poll. A success
fills that slot once. Resume with the missing placements. On exhaustion
roll back the accepted slots and test the last refused slot first on the
next empty registration. An ambiguous reply retains its cleanup obligation.
Renewals with reservations, pose deltas and removals keep their own rules.

#### Journal visibility

Use `--journal` on both `vr-player-scene` and `check-vr-player` to
distinguish a temporary loss of visibility from a rejected contact request.
Start a new contacts scene with `--guard-player` and a fixed camera.
For the male fixture also pass `--himbo-armor`. With a diagnostic DLL
and a hand test add `--journal` to `replay-vr-contacts --player-reach`.
The scenario opens and closes the Journal once through DevBench. It
checks UI state and the actual menu list separately. It never sends a
keyboard shortcut or dismisses a message box.

| Sample | Shapes visible | CBPC result |
| --- | --- | --- |
| Before opening | 10 | All 95 male or 108 female calls accepted |
| Journal only | 0 | Matching removals reported, zero recorded slots |
| After closing | 10 | Full count restored under a new model generation |

Require the same actor, world, branch and shape inventory throughout.
The joined pose and hand test must still pass after closing the Journal.
An engine command marked queued and a successful Autotest exit cannot
establish this. The diagnostic log distinguishes the time of the first
confirmation from the later Papyrus observation.

The active player clone shares an ancestor with the visible parts. The
runtime checks that branch before and after reading the parts so a single
change cannot divide the roster between two visibility states. A failed
pose scan carries its original result to both the fit and publication
checks. Do not substitute a later read of the same graph.

In `20261229-001211-3540a5` the female body became visible again, but
the contact count went from 108 to 0 and stayed at 0 after closing.
Two consecutive model mismatches had blocked the binding while the
Journal was open. The observer stopped later on a SteamVR process
identity check. That run cannot establish which individual shape changed.

For a previously verified player, an inconsistent shape scan suspends
contacts. Scans during the Journal cannot confirm a permanent mismatch.
Once the Journal closes, two consecutive mismatches reject the binding.
Only a complete match can restore contacts. A fresh malformed clone,
wrong owner, wrong assets and a missing or different evaluator still
fail immediately. The native `claw-physics-authority` tests exercise
repeated inconsistent scans on both bodies, including a bad extent that
persists after the Journal closes. The game test checks real visibility,
registration and events separately. A successful run need not encounter
the same intermediate visibility pattern.

For the interrupted update control, use `--journal-stress` instead of
`--journal` in both commands, separately from hand holds. It repeats
the 14 steps six times in the same transformation with pre-open read
delays of 0.30, 0.11, 0.47, 0.22, 0.66 and 0.91 seconds. The checker
links each restored bank to the next initial bank on the same actor.
This varies the phase of the menu relative to the provider callbacks.
Only a trace with a pending group at the boundary demonstrates that race.
The native contact tests also force the boundary deterministically at
each transfer group, with a current owner and with revoked authority.

While hiding, a claimed group may finish reporting the operations it
already performed. A confirmed removal clears exactly that reservation
if the same actor, root, generation and claim are still current. The
interrupted pose cannot advance or publish. Lost authority or an unknown
removal keeps the reservation. A later false reply alone cannot clear it.

Both models completed six consecutive cycles. In the sixth female cycle
(`20261229-113009-ee73c9`) hiding interrupted an update 192 ms after
the open request. All 22 replies were known. The three readings were
108, 0 and 108. The interrupted offer never qualified a hidden body.
In the male run (`20261229-113808-4e36a0`) the first group of 24
placements and two individual probes were declined before the first
cycle. The same ticket succeeded after 1,235 ms. All six cycles then
returned 95, 0 and 95.

To exercise a persistent refusal on the female player, use a separate
test copy of the contact overlay. Add ` AND IsMale()` only to the
`CLAWContactLBreastP1Receiver` condition in
`SKSE/Plugins/CBPCMasterConfig_CLAWVRContacts.txt`. Pin that exact file
and leave the provider DLL untouched. Slot 120 must fail. Check that the
26 other accepted areas of the first group are removed, that subsequent
attempts start with 120 alone, and that no partial set gets acknowledged.
Restore the original config before the positive controls.

The native `claw-vr-contacts` test also refuses each active slot in turn.
For each of 451 slots across four layouts, reject the first one to five
placements, with and without a priority hint. A separate provider mask
checks that confirmed placements are never appended twice. The fifth
refusal requires a failed transfer and complete removal of its partial set.
These 4,510 cases exercise registration logic independently of game timing.

After loading a human save, a provider can also decline a removal.
In `20261229-115458-96ab96` the first cleanup after the second
transformation got 24 negative replies. The 95 indices stayed reserved.
The next full transfer succeeded 2,325 ms later, before the first
measured pose. This is a different path from retrying a fresh placement.
The public API cannot enumerate the provider's private state.

The native `checkReloadedReservations` test keeps a separate provider
map for an empty provider and for every possible single surviving
index on both bodies. It rejects a duplicate append, requires exact
replacement and removes the full set again. In the empty case a
control also declines the verification detach. The transfer must fail
and preserve that slot for cleanup.

If this recurs, check the helper reason and outstanding ledger first.
For a diagnostic repeat, keep the profile and scene fixed. Change only
the pinned CLAW runtime to the build with `CLAW_TRACE_VR_POSE_ACK`.
Match each token to the claim, detach and append reply groups, any pose
invalidation and the final acknowledgment. A published snapshot alone
does not identify a missing reply, a refusal or a stale pose. Reject
the run for contact coverage even if the transformation itself worked.

### Controls for the player scene

Pass the same optional flags to `vr-player-scene`, `check-vr-player`
and, for a diagnostic reach, `replay-vr-contacts --player-reach`.
Omitting them preserves the original scenario for a direct repeat.

* `--guard-player` checks the active cell, health, death and combat
  between holds, including before the cast and after the return.
  A failed check disqualifies the session. This samples the player
  at checkpoints, so it cannot exclude all activity between them.
* Use `--himbo-armor` for the male Nord fixture at 75% weight when
  the runtime body takes the name of armor add-on 00000D67 and armor
  00000D64. The test checks both pinned HIMBO weight files. In MorphBench
  0.11.0, blend the two `HIMBO - Body HP` vertex arrays with weights
  0.25 and 0.75. Check that ArmsSide has no offsets at 0, 734 or 14596.
  The test compares these three CPU positions and the full triangle
  fingerprint before and after transformation, and still requires the
  complete inventory to return. It pairs each probe with the adjacent
  inventory because child paths can change when the human body reloads.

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
