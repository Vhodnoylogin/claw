# CLAW 0.15.0 RC4 · Beast Form view

**Pending a physical headset check.** The [RC3 male headset failure](release-0.15.0-rc3.md)
motivated a reversible change to the player rig. The SE archive, player
meshes, morphs, input bindings and contact layout remain unchanged.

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
