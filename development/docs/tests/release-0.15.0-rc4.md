# CLAW 0.15.0 RC4 · Beast Form view

**Male headset review completed.** The [RC3 male headset failure](release-0.15.0-rc3.md)
motivated a reversible change to the player rig. The SE archive, player
meshes, morphs, input bindings and contact layout remain unchanged.

## RC4 physical headset review · 30 December 2026

The owner ran the male player profile with OpenComposite Unleashed 5.0.6
and VRIK 0.8.8. The ordinary Beast Form cast succeeded. The owner reported
a clear first-person view and later confirmed the expected change of coat
on a female NPC. Body size changed from 1 to 1.10, the view offsets from
10/13 to 16/23 and the shoulder lock from 0 to 1. The human values
returned on reversion. Player height and VR scale stayed at 4 and 70.

The owner could not reach the ground with the paws. This observation
does not isolate the cause. The run did not use HIGGS, PLANCK or CBPC.
It does not establish female first-person comfort or physical grabs.
The combined FOMOD uses the same game files for each configuration.
The original gameplay observations were made with the component builds.

## Physical control · 30 December 2026

The player launched Skyrim VR 1.4.15 with the male Tamaska body, Werewolf
Body for VR 2.4, stock VRIK 0.8.8 and OpenComposite Unleashed 5.0.6
over SteamVR OpenXR. MO2 Bridge confirmed the file providers and the
absence of CLAW and CBPC. The session used the Autotest VR 0.6.4 bootstrap
helpers and direct DevBench 1.43.0 readings. The player reported a clear
view and working finger movement. Two ordinary Beast Form casts succeeded.
The baseline VRIK size, forward distance, upward distance, player height
and shoulder lock read 1, 10, 13, 4 and 0 respectively.

[Pose reduction](../../claw%20vr/test/components/vr-body/headset_pose.py)
kept 35 stationary windows from selected holds. Values are medians in
game units. Height uses the player's position as origin. Forward and up
are camera offsets from the named third-person bone along the actor's
heading and the world vertical. Positive pitch points down.

| Hold | Start frames considered | Kept | Pitch ° | Height | Spine2 forward / up | Neck forward / up | Head forward / up |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nord | 91016–91610 | 3 | 6.6 | 126.2 | 13.2 / 34.7 | 9.8 / 12.9 | 11.4 / 5.7 |
| Wolf forward | 94874–95330 | 4 | −1.5 | 132.8 | 33.3 / 28.0 | 17.5 / 7.0 | 20.0 / −0.5 |
| Wolf down | 96393–96988 | 6 | 59.3 | 119.6 | 38.2 / 12.6 | 21.6 / −7.6 | 10.2 / −17.2 |
| Wolf down | 97195–98780 | 17 | 63.5 | 118.1 | 37.8 / 11.5 | 21.3 / −8.8 | 9.0 / −17.9 |
| Wolf left | 101654–101963 | 3 | −10.1 | 129.4 | 26.5 / 23.0 | 17.0 / 4.0 | 19.6 / −3.8 |
| Wolf right | 102402–102839 | 2 | −3.0 | 129.5 | 24.8 / 25.2 | 16.4 / 4.8 | 19.6 / −3.8 |

For example, window 94993–95088 began at player XYZ
`6065.22, -19885.96, 4976.03` and camera XYZ `6069.65, -19872.79, 5108.86`.
Spine2 measured `6071.03, -19905.90, 5080.68`, neck
`6070.41, -19890.31, 5101.75` and head `6070.75, -19892.75, 5109.34`.
Actor scale read 1.13 for the wolf and 1.03 for the Nord.

Each sequential NetImmerse XYZ read used the midpoint of the camera
readings around it. Require a stable race, advancing time, at most 0.1
units of actor motion, at most 1.25 units of camera drift and spans of
at most 3° yaw and 2° pitch. Exclude the early paused reading. The player
moved between holds, including during window 96586. The camera is a
DevBench measurement. It gives neither eye's final position or clearance
from the skin. The different pitch and position of the human and wolf
prevent using the height difference as an exact adjustment.

## Differences to investigate

326 shared skeleton nodes match in parent and local rest transforms
within absolute and relative tolerances of 0.00001. The control skeleton
has a SHIELD node on disk. CLAW supplies it during rig setup. In the
male player NIF, seven visible CLAW shapes have 5,392 vertices weighted to
the neck across the body, chest and fur. The Tamaska first-person alias
and both weight endpoints each have 2,272 vertices weighted to the head
and none to the neck. All five Tamaska shape names appeared under the
equipped body at weight 75 in the game. This can change which surfaces follow the
neck when the head moves. The controls also differed in runtime setup.
RC3 has no equivalent physical pose series. Neither the cause of the
obstruction nor the difference in grip behavior has been isolated.

## RC4 checks

Offline tests covered repeated transformations, a rejected setting change,
interrupted restoration, user edits, conflicting locks and nested dialogs.
Autotest 0.6.4 accepted fourteen scenario configurations across both sexes
with Geometry 1.1.2. The four body profiles at nine morph states gave
4,059 contact primitives in MorphBench 0.11.0. Maximum support gap was
0.00001932 game units. This tests the geometry independently of CBPC
registration and delivery.

## Virtual headset comparisons

The [VR trial matrix](../../claw%20vr/test/resources/inspection/vr-addon/beast-view-rc4.json)
records the three original distribution hashes, dependency versions,
installation choices, load orders, scenarios and outcomes. The product
revision is `3eab045`. Subsequent changes concern verification only.
The installed player options were stock human bodies, both SE motion
options off, no OBody, and a separate VR Body entry. Contacts was added
only in the designated profiles. Tests used a right-handed virtual Vive
with a fixed height of 1.65 m. The physical Tamaska session used OpenComposite.

Two male RC3/RC4 pairs used the same inputs, plugin order and controller
commands. The two changed files among the 166 VFS checks were the runtime
DLL and its guide. Only the four expected active VRIK values differed in
the scenario assertions. All four runs began and ended with the camera
119.5 game units above the actor root. In the eight-direction pair
(`o01`, `v04`), the first forward hold changed from 128.05 to 154.55
above the root and from 35.45 to 43.64 forward of Spine2. Exclude two
unstable RC4 brackets out of 24. The old control retained all 24.

For the surface pair (`s03`, `s01`), two matching CPU streams supplied
2,368 vertices across the upper chest, blend and fur. A separate bone
inventory for each pose and the installed NIF binds drive the reconstruction
in MorphBench 0.11.0. Values below are median unsigned distances from the
bracketed engine camera to the nearest triangle, in game units. Angles
are requested headset positions. Raw world Euler pitch is recorded
separately and can change sign at steep angles.

| Hold | RC3 | RC4 | Retained RC3 / RC4 |
| --- | ---: | ---: | ---: |
| Forward | 11.82 | 15.20 | 3 / 3 |
| Down 25° | 8.54 | 14.00 | 3 / 3 |
| Down 60° | 2.20 | 11.61 | 3 / 2 |
| Down 75° | 1.66 | 10.49 | 3 / 3 |
| Back to level | 12.66 | 19.38 | 3 / 2 |

At 75°, the camera was 1.25–1.29 units behind the nearest fur point
in RC3 and 9.75–9.84 units ahead in RC4 along the actor's heading.
At this angle RC4 was also lower than RC3 in world Z. The fit follows
the shoulders. An unsigned distance to these three surfaces cannot
determine inside or outside, occlusion, clipping or either eye's view.
This comparison measures the combined changes. It cannot isolate the
contribution of any one setting.

### Female player

Two Body-only sweeps (`f10`, `f11`) used the same Nord save, 166 file
checks and 419 steps. Only the node requests and the scenario title
changed. Both had 14 stable camera brackets out of 15 in Beast Form.
The height above the actor root went from 119.5 to 153.45 and 153.44
respectively at the first forward hold and returned to 119.5 in both.

**No female camera-to-chest distance is qualified.** In each run the
two pre-skin streams agreed. Both original NIFs contain the chain
`NPC Spine2 [Spn2]` → `CME Spine2 [Spn2]` → `Breast P1` → left and right
PreBreast P1 → Breast P1. On the player, both P1 slots lacked node
transforms. The table counts original vertices with every positive
influence resolved and triangles with three such corners.

| Shape | Weighted missing slots, zero-based | Supported vertices | Supported triangles |
| --- | --- | ---: | ---: |
| body_CLAWChest | 17, 18 | 1,682 / 2,166 | 2,751 / 3,850 |
| ChestBlend | 9, 10 | 1,404 / 1,410 | 808 / 820 |
| fur_chest | 7, 8 | 181 / 492 | 120 / 328 |
| Total | | 3,267 / 4,068 | 3,679 / 4,998 |

In `f11`, all 90 third-person inventories had the same actor handle,
epoch and paths for the two Spine2 nodes. The first human inventory,
65 Beast Form inventories and 24 return inventories all lacked the exact
`Breast P1` branch name and its queried descendants. The gap is present
by the first observed wolf frame. The observations do not establish
which skeleton the engine retained or how the GPU drew these vertices.
The full replay rejected both runs. The separate coverage report uses
the original palette order without filling in missing bones.

## Returning to human form

The two six-cycle Journal tests (`j06`, `f09`) read all six VRIK values
inside the open menu and again after closing it. In each cycle the body
size, height lock and offsets returned to human values, then back to the
wolf fit. Player height and world scale held at 4 and 70. Contact counts
went from 95 to 0 to 95 for the male and 108 to 0 to 108 for the female.
The first reading of each initial series preceded readiness. The next
eleven readings were complete. A zero count alone cannot identify an
unsuccessful registration. Status 10 after reversion denotes reserved
slots with no active wolf receivers.

In `i01`, a separate installation of the original VRIK archive received
one call to its settings writer inside the open Journal. The output
mtime fell between the adjacent observations. Its hash matched the
collected file before restoration. All five persisted fields were human
values. The height lock was checked in memory. The shared INI retained
its original hash and timestamp. This covers the writer independently of
the MCM controls.

In `l02`, two timed transformations bracketed a human save and load in
one process. The saved morph input returned after clearing it. World
generation advanced from 1 to 2. Receiver generations were 6, 10, 13 and
16 for the first wolf, human, loaded human and second wolf. Human
calibration returned twice. All 24 final body checks matched.

For the female player, `n01` saved a verified female Nord with CLAW
absent. The next process loaded the pinned ESS/SKSE pair. The initial
VR fallback disarmed before load and activation followed post-load.
The first observed family was `CLAW.VanillaFemale.Weight1` with an empty
contact bank. This covers adding CLAW to an existing save. Selecting a
female player during new game with CLAW already active remains untested.

## Delivered chest events

The normal Contacts runtime used CBPC 1.7.2 VR. The original archive
matched Nexus file 797866. An offline FOMOD selection reproduced all
17 installed files and the empty log placeholder. The historical installer
clicks are unknown. The configured observer was a separate MO2 entry.

After opening and closing the Journal, the right virtual controller
alternated between a far position and a planned chest contact. Counts
refer to `CLAWContactChestReceiver` for the player in the final second
of each hold. Other nodes, including hands and forearms, also fired.

| Case | Far | Near | Far | Near | Far | All received events in the five intervals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Male `e02` | 0 | 3 | 0 | 3 | 0 | 290 |
| Female `e05` | 0 | 2 | 0 | 2 | 0 | 280 |

The 128-entry buffer rolled over. Its later snapshots were partial.
The overlapping records matched exactly, covering each sequence number
once in the union. This checks delivered callbacks by node. It does not
identify the exact primitive, measure finger motion or establish complete
physical collision detection.

## Limits and exclusions

There were 25 queue admissions. Fourteen scenarios completed their
Autotest checks, including two RC3 controls, a Nord preparation without
CLAW and the two coverage-only runs. Ten failed and one was blocked
before game launch. Of 24 game processes, 21 recorded normal close
with exit code zero. One exited with code zero after a VRIK welcome
dialog blocked startup, one timed out and one crashed. All 25 admissions
closed after restoration with unchanged original saves. The attempts
used different scenarios and are not an estimate of player crash rates.

The stock weight-linked mode completed with an empty independent preset
catalog. The missing optional BodySlide folder produced a log error.
The linked calculation bypasses the independent preset lookup. The
independent preset mode was outside this comparison.

One attempt (`b01`) timed out before DevBench produced advancing frames.
Two samples placed the startup thread in the application compatibility
and virtual file system call chain. The last SKSE plugin name does not
establish a cause. A separate attempt (`j03`) stopped on combat and
crashed while exiting. The stack involved a weapon enchantment and a
shader effect. Attribution is unresolved. Both attempts remain failures.
The remaining exclusions and all process outcomes appear in the matrix.

## Physical acceptance still required

Both VR variants use the same VRIK fit. Test the unchanged core with
both SE motion options off, then each VR variant from its exact archive.
Use the same headset, runtime, calibration, sex and controller bindings as
the control. Keep test tools separate. Verify the winning DLL and player
mesh in the VFS. Keep the original INI and compare the saved values.

1. Start human, record neutral height and both eyes, then transform.
   Check shoulder height, the forward view, both turns, looking down,
   physical crouching and reaching. Stop if the view becomes uncomfortable.
2. Check Journal, VRIK MCM and the calibration dialog. Cancel calibration.
   Look for human settings while open, restored wolf settings after closing
   and no height change on unrelated pauses. Verify the saved INI again.
3. Allow the ordinary return. Verify the human scale, view and hand reach.
   Repeat to catch cumulative changes. Check a human save and reload.
4. Repeat separately with Contacts. Verify actual registration and callbacks
   through menu transitions. Use [the scene checks](../../claw%20vr/test/README.md)
   for virtual controllers. These checks cannot certify physical comfort.
