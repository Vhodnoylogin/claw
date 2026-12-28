# TEST VR sightline isolation

For the current player mesh, see the [0.15.0 torso fur comparison](torso-fur-015.md).
The earlier QASmoke controls below describe the original reference mesh.

Use the 3BA player in the controlled QASmoke review. Preserve the VRIK DLL,
the third-person and first-person equipment records, the original TRI files,
the camera and game pose, skin, animation sources, and actor weight. A menu
preview does not replace a real Beast Form in the owned virtual headset.

The reference pair comes from Tamaska run 20261215-111026-1d2050. The mirror
lagged the pose request. Its downward-1 image still looks level. The later
downward-held-1 shows the intended downward view. Keep both pairs unmodified.

## Ordered controls

1. Record the stock CLAW add-on with XP32. Verify a single active Body32 clone
   at slot index 2. Follow the clone identifier on every reading. The ARMA
   path alone cannot identify the 21-shape player body.
2. Build disposable first-person copies of Body_0.nif and Body_1.nif for the
   female and 1stperson_werewolf_hands.nif. Each source has SHA-256
   00f7757f434e9bd5314f3cd39b1435bdb02868caab1bf9031d6fd4f05b452693.
   Use body_resource.patch_hidden with the Morphbench NIF block table and
   PyNifly flags. Require a single low bit per listed BSTriShape and verify
   the output with selective_visibility.compare_readback.
3. Run the successive controls below. Restore between sessions. Each row
   lists cumulative changes relative to the original visibility flags.
4. Independently restore all original bodies and compare only the winning
   skeleton. The path applies to other wolves too. Use the single-player
   fixture. Do not ship any of the diagnostic models or third-party assets.

| Control | Additional hidden shapes | Visible |
| --- | --- | --- |
| held-series | none | 10 |
| isolate-fur | ChestBlend, fur_arms, fur_back, fur_belly, fur_chest, fur_shoulders, fur_tailtip | 3 |
| isolate-body | all seven above and body | 2 |
| isolate-claws | all seven above, body and body_CLAWChest | 1 |
| isolate-rig | none, alternate skeleton only | 10 |
| isolate-rig-arm | none, four renamed XP32 aliases | 10 |
| isolate-rig-all | none, 19 renamed XP32 aliases including fingers | 10 |
| isolate-rig-name | none, one lookup name changed in the working reference skeleton | 10 |
| isolate-rig-marker | none, XP32 with an empty SHIELD attachment | 10 |
| isolate-rig-combined | none, XP32 with 19 aliases renamed and the same attachment | 10 |

For isolate-rig-arm generate an external copy using
`claw/src/python/vr/prepare_ik_aliases.py --arm-only` and the skeleton,
bodies, Morphbench, PyNifly and output arguments in the VR body guide.
The SHA-256 of the XP32 source is
`b64b614d06eb854512ef4a9d6b08777fe0f9580f47d495d20db16dabb9fc2dd0`.
The review copy must hash to
`db42fe38c578f32828153f5f461c87e1676bfec99e28d4b645ba93c3bdd79d89`.
Use a disposable overlay for the single werewolf skeleton path. Never modify
the installed source. Check that the remaining 63 winning files agree with
the held-series baseline. The four empty aliases also have potential consumers
outside CLAW. Test callbacks and hand poses separately before any deployment.

The working reference is the skeleton alone from Werewolf Body for VR with
SHA-256 `12ff72f48c3f9c2109582473dc63a09cd010e9b183ccdd5c0d0c2de32a8b8421`.
Do not substitute its body or animation files in this comparison. For the
name-only negative control, change the first character of the existing
SHIELD name to X at offset 10605 in a fresh copy of the reference.
Validate the original string table entry against the named NiNode first.
The node, extra data and controller stay in place. This isolates the name
lookup and cannot establish the effect of entirely removing the branch.

## Reproducing the XP32 controls

Use the installed XP32 skeleton as a read-only input. Generate the 19-name
variant with `prepare_ik_aliases.py` without `--arm-only`. Its SHA-256 must be
`cf437c111391a3be08e411c63596a5116acb966cd26fdd072f3e691919fa4e5b`.
Run `claw/src/python/vr/prepare_xp32_marker.py` once on each input.
Supply `--skeleton`, a fresh `--out-dir`, `--pynifly`, `--morphbench` and
four `--body` arguments for the male and female core and first-person high
weight bodies. Keep each proof.json with its output. The tool verifies all
345 original transforms and the exact byte reversal. Each candidate adds
one empty identity child of the left hand. It adds no skin weights.

Compare the original, aliases alone, attachment alone and both changes in
four separate sessions. Use a temporary overlay on the same path each time
and verify the actual winning file. The only varied asset is shared with
other werewolves, so keep these controls in an isolated solo session.
The reference skeleton supplies no bytes to either generated control.

## Observations

Capture three pairs per pose at 0 and 25 degrees, followed by a neutral
tracking check. Discard the first pair at each pose from the optical estimate.
Observe the player on both sides of each series. With the initial and retired
topologies this uses six of eight requests. Keep the same actor incarnation.
Require independent VFS, process ownership, transformation, recovery, normal
exit and live contact checks when those properties are under review.

Run visibility_intervention.py with the lifecycle JSON and the extra shape
names after --hide. Run visibility_optics.py with the run directory, reference
claw-camera-eyes directory, and the same --hide arguments. Tools live in
claw vr/test/components/vr-body. The second tool requires NumPy and OpenCV.
Compare 81 central patches at 25 degrees. A larger count means more of the
known background matches. It does not validate body visibility, eye freshness,
simultaneous display or physical headset quality. Inspect the whole image for
missing hands, distorted seams and clipping. Do not accept an intervention
that simply removes the player's body.

## Direction and deep pitch regression

Keep the same owned 3BA actor, live body clone, neutral hand positions and
initial HMD position for the entire sequence. Rotate only the HMD. In the
OpenVR coordinate system use positive yaw to look left and positive pitch
to look down. The ordered controls are in
`test/components/vr-body/gaze_sweep.py` in this add-on.

| Test | Ordered pitch or yaw in degrees |
| --- | --- |
| Directional | 0, up 35, left 55, right 55, down 25, down 60, 0 |
| Pitch isolation | 0, down 25, 40, 50, 60, 75, 0 |

Use the body snapshot before the first hold, after hold four and after the
return to neutral. Save three unscaled pairs per pose in claw-camera-eyes.
Keep the first attempt for transport diagnosis and exclude it from the two
held observations. Require valid HMD matrices and game identity, advancing
compositor times and independently verified original files for both eyes.
Observe reversion and profile restoration. Never change the global skeleton
on an installed profile to run this test.

Run `python -B gaze_sweep.py RUN_FOLDER` with the original state, result,
CLAW-0140-LIFECYCLE.json and eye directory. For a pitch control use
`--pitch-sweep --hide` followed by the exact additional shape names.
Review all edges at full resolution as well as the center. Reject opaque
or transparent cards between the eye and the scene, stretched polygons,
the inside of the head, or a missing arm. The front paws may enter from
the lower corners. At steep angles the outer torso should be visible without
the camera crossing its surface. A restored session and matching matrices
cannot establish visual acceptance. Record that judgment separately.
