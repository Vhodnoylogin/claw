# CLAW VR inspection scenes

The [scene catalogue](resources/inspection/vr-addon/README.md) lists the existing fixtures.
Keep live profiles, saves, captures and measurement output outside this repository.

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
wolf only. Recheck all 15 influential nodes of body_CLAWChest from its actual
palette, compare controller tracking, and restore all settings before reversion.
The camera diagnostics used a build without the optional adaptive contact
header. The left arm is asymmetric, and exterior body coverage remains open.
Do not install this patch as a player fix.
