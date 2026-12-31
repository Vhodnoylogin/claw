# CLAW VR

CLAW VR extends the main mod with the player's first-person werewolf body and
optional contact integration. [CLAW](../claw/README.md) and VRIK are required.
HIGGS is optional for hand interaction. CBPC is required for the CBPC collision
profile. The main mod owns the common werewolf anatomy, matrices, coat routing
and native runtime. The add-on reuses those resources and the installed
Elegant texture dependency.

Use SKSEVR and the VR Address Library for your installed executable.
Both VR installer choices check the [runtime family](../docs/core/universal-runtime.md)
and required interfaces. The optional contact layer also verifies the
CBPC Papyrus signatures and CLAW assets. The CBPC option routes female
werewolf P1 bones to the installed Breast preset. Standard leaves them alone.

The desktop mirror shows the view from the player's eyes. After transforming,
look down toward your hands to check the paws. Looking straight ahead can
leave both paws below the frame. In the [VR test scene](test/resources/inspection/vr-addon/README.md)
both paws came into view at a downward pitch of 25°. Your hand position
and VRIK calibration affect this angle.

| Task | Source |
| --- | --- |
| Build the add-on | [VR body builder and packaging](src/components/vr-body/README.md) |
| Qualify the geometry and first-person body | [Technical notes](../docs/vr/vr-body.md) |
| Inspect both body families and contact | [Saved test scenes](test/resources/inspection/vr-addon/README.md) |
| Continue development | [Graph and acceptance evidence](../../architecture/graph/README.md) |

From the repository root, run python -B development/tools/build/build.py test-vr. Run
python -B development/tools/build/build.py vr --help for exact archive inputs and an
external output path. The diagnostic scenes use the TEST VR stand and
disposable actors. Generated archives and sessions stay outside Git.

For the 0.15.0 development add-on, build the [VR runtime](../claw/src/cpp/README.md)
with `-DCLAW_RUNTIME=VR` in a fresh build tree. It supplies the only active
`CLAWDistribution.dll` in a VR profile. The SE runtime and stock
FSMP reader are for flat-screen Skyrim. Only the reviewed static resources
are shared with the VR preflight. Keep the older 0.5.0-rc3 installer paired
with its recorded core when replaying historical tests.

To derive the player meshes from an SE archive, run
`python -B development/tools/build/build.py vr --core-archive ARCHIVE --seven-zip EXE
--skeleton NIF --morphbench APP --pynifly IO_SCENE_NIFLY --out NEW_DIRECTORY`.
Keep the matching JSON receipt next to the archive. The builder resolves
both static weight endpoints through the installer before splitting the
player body. Only the VR DLL may replace an SE runtime file. All 30
remaining destinations must match the reviewed static installation.

| Static SE archive | VR overlay |
| --- | --- |
| 0.14.0 | 0.15.0-dev.1 |
| 0.15.0-dev.1 | 0.15.0-dev.3 |
| 0.15.0-rc1 | 0.15.0-rc1 |
| 0.15.0 | 0.15.0 |

The two matched packages use the dev.3 exterior fur mesh. The core
installer removes the local compiler paths and machine details from the
Papyrus headers. The packager checks the resulting 30 static files with
a separate digest and rejects an older core under a newer label.

The female first-person mesh now renders the outside of the torso fur
cards. This clears strands that crossed the bottom of the view when
looking ahead. Looking down still shows both paws in that test. The morphs,
male mesh and third-person bodies are unchanged. Replace the whole
overlay and use the matching runtime. The DLL from dev.2 recognizes the
old player mesh, even though its SKSE version is the same.

### Beast Form view

Calibrate in human form. Both VR DLLs use the public VRIK interface on the
validated right-handed player rig. The temporary fit multiplies `bodySize`
by 1.10 up to 2.0, raises the minimum forward and upward distances to 16
and 23, and leaves `lockHeightToBody` off to preserve room-scale tracking.
A greater custom distance stays in effect. CLAW leaves `playerHeight`, `vrScale`,
the near plane and controller bindings alone.

CLAW restores the settings it still owns on reversion or loss of the rig.
The journal hosts MCM. Entering it or a calibration dialog temporarily
restores the human values because VRIK can save settings on a control change.
After dismissal, CLAW reads the current calibration again. It does not
save an INI or reset unrelated VRIK settings. A missing API, an existing
camera lock or conflicting changes can prevent the fit for that rig.
Calibrate before transforming and avoid tools that save all VRIK settings
directly during Beast Form.

The [earlier virtual Vive comparisons](test/resources/inspection/vr-addon/sweep-015.json)
used fixed settings. The [headset control and RC4 checks](../docs/tests/release-0.15.0-rc4.md)
distinguish those observations from the new fit.

Build the body component with `python -B development/tools/build/build.py package-vr`.
Supply `--esp` (the reviewed CLAW - VR Body.esp), `--resources` (a directory
containing install-manifest.json and resources), `--seven-zip`, `--runtime`
(the VR-only DLL), `--core` (the same SE archive with its JSON receipt)
and a new `--out` path ending in .7z. Omitting both native inputs reproduces
the historical installer. The builder checks the archive, both projected
player choices, the armor override, the static world meshes and the exported
runtime list. Both SE gravity choices must stay off. In the resolved profile,
require the VR DLL and the matching player alias from the overlay. Keep older
contact overlays disabled. Check the actual VFS before starting a session.

## Release installer

Install the matching CLAW 0.16.0 core with both SE motion options disabled.
Install **CLAW-VR-0.16.0.7z** after the core and XP32. Both bodies are
included. Under **Physics**, select **Standard body** or install CBPC for
VR first and choose **CBPC touch detection** for touch events and female
werewolf breast motion. Enable CLAW.esp followed by CLAW - VR Body.esp.
Replace the entire installation when changing options. Remove any older
standalone CLAW contact overlay.
Build one Nexus file from the two checked components. Use absolute paths
and an empty output folder. Keep the core JSON receipt beside the core.

```powershell
python -B development/tools/build/build.py package-vr-fomod --core "$inputs/CLAW-0.15.0-SE.7z" --body "$inputs/CLAW-VR-0.15.0.7z" --contacts "$contactBuild/Data" --seven-zip $sevenZip --out "$out/CLAW-VR-0.15.0.7z"
```

The [release recipe](../tools/release-builder/resources/vr-0.15.0.json)
pins the matching core, runtimes, contact layout, scripts and assets.
The same build can consume the private RC4 contact ZIP as an input.
Only the final installer goes to Nexus. Its adjacent JSON lists the
installed SHA-256 values for all four choices. Each installs one VR
runtime. Only the CBPC choice supplies the extra skeleton and scripts.

## First-person visibility before a VR test

Run `python -B development/tools/build/build.py check-vr-view` with absolute
paths to `--core` (the installed static world assets), `--body` (the VR
resource tree), `--manifest` (its install-manifest.json), `--skeleton`
(the reviewed reference NIF), `--morphbench` (0.11.0 app), `--pynifly`
(launcher/vendor/io_scene_nifly) and a new `--out` JSON file.

For a resolved player profile, set `--body` to its effective Data tree
and supply `--player-sex male` or `--player-sex female` from the intended
character. This verifies the winning `1stperson_werewolf_hands.nif` against
the reviewed high endpoint. Without that argument the report covers the
six first-person files and their world counterparts only.

For the packaged 0.15.0 preview, also pass `--vr-receipt` with the JSON
beside the add-on archive. Point both `--core` and `--body` at the same
resolved Data tree, including the winning XP32 werewolf skeleton. The test
checks that file independently of `--skeleton`, verifies the armor plugin
and VR-only DLL, and rejects a leftover SE reader. An empty
`installedProfile` means the test did not inspect these winners.
The result describes the supplied files. Confirm the profile's VFS winners,
active plugins, right-handed controls and VRIK before entering Beast Form.

When preparing a private Skyrim Autotest run, add `--autotest-roots CORE VR XP32`
to the same command with `--vr-receipt`. Supply the three absolute physical
mod directories that contain Data-relative files. Keep the effective Data
tree as the input for `--core` and `--body`. The tool checks the installed
bytes and returns `installedProfile.vfs_pins` for the six world files, six
first-person files, player alias, armor, VR DLL and XP32 skeleton. The SE
reader must be absent. Merge these rows into your local configuration by
relative path, keeping existing test dependencies and rejecting conflicts.
Do not share the resulting machine-specific paths. Run config-check, then
require the matching prelaunch VFS observation from the managed session.
This detects a different physical winner before dispatch. It cannot show
which of several identical meshes was attached to the player at runtime.

This checks the two weight endpoints for both sexes. It respects inherited
NIF visibility and compares named shapes, body morphs and TRI links against
the paired world body. It applies to the split chest and hidden male anatomy
profile. A successful file check cannot establish which clone the engine
chose or what either eye can see. For that, retain the active clone, bone
palette, runtime visibility and both camera projections from the same frame.

## Checking a player transformation

Use a disposable, right-handed VR test profile with the verified file
driver, VRIK and Autotest Geometry 1.1.1. Use the 3BA female or HIMBO male
fixture in Realm of Lorkhan. Run `python -B development/tools/build/build.py
vr-player-scene female SCENARIO` or substitute `male`. The tool writes
only a scenario. Check the configuration and VFS pins, then use one
managed Skyrim Autotest run through the shared launch queue.

Save the managed JSON outside the game directory. Use
`python -B development/tools/build/build.py check-vr-player MANAGED REPORT`
with the matching MorphBench report. This checks 66 attached inventories
over level and downward views, the same actor and branch, and the body
and arm fur topology, bind transforms, weights and original indices.
Geometry may report missing skin slots. Never substitute a delayed cache
for a missing current pose. The first female arm fur partition is empty.
Preserve its four -1 entries and keep the second partition at index 1.

The vanilla spell expires naturally. Recheck the human inventory over
24 observations after the race change, including the last three, along
with the morph keys, rig lease and VRIK settings. Inspect both eye images
independently. A file visibility flag or scene inventory cannot prove
unobstructed vision in a physical headset.

## Optional VR contacts

The optional CBPC setting requires
CBPC for VR, the matching CLAW core, VR Body, VRIK and XP32 assets.
It supplies private contact targets for CBPC's existing colliders. It does
not install CBPC, change the user's VRIK settings,
or provide grabbing, haptics or tail movement. FSMP motion is independent.
The default build and SE do not enable this overlay.

| Geometry | Male | Female | Coverage |
| --- | ---: | ---: | --- |
| NPC | 120 | 128 | Torso, limbs, head, muzzle, ears and tail |
| Player | 95 | 108 | Visible first-person regions only |

In the [player and NPC trials](test/resources/inspection/vr-addon/contacts-reach-015.json)
the chest responded on both player bodies when we moved a virtual hand
to it. The events stopped when we moved the hand away. A male NPC also
responded at the spine and tail. These observations cover CBPC events
on the tested bodies. They do not establish feedback in a physical
controller or the force of a touch.

When you use Beast Form, CLAW prepares the contact names while the game
is still changing your skeleton. This keeps a badly timed CBPC scan from
leaving you without touch for the whole transformation. The areas appear
only on the visible werewolf body. If CBPC is still getting ready, CLAW
retries one area first and then fills in the rest. A persistent refusal
cancels the attempt. The body and paws still work independently.

Opening the Journal in Beast Form can hide the entire body. CLAW removes
the contact areas while the body is hidden. After you close the Journal,
give the game a few seconds to restore the contacts. You can stay in Beast
Form. A different mesh or a partially hidden body still fails validation.
See the [registration checks](test/README.md#when-the-player-has-no-contact-areas)
for the limits of this recovery.

The [vertex ranges](resources/contact-support.json) describe the supported
NIF and TRI revisions. The native adapter reads each geometry's indexed skin
transforms and the private receiver transforms in one snapshot. The worker
fits the active regions after morphing. CBPC uses the full node matrix for
the endpoints and its separate scalar for the radius. The world-space check
also applies to retained regions. Slot 20 is the NPC muzzle sphere. All other
active slots are capsules.

The host uses the public CBPC Papyrus API and reserves affected-node indices
starting at `0x434C0000`. It updates disjoint groups and records replies per
actor. A declined detach cannot prove removal. If the player becomes human
and the wolf leaves disappear, status 10 retains those indices. A returning
wolf must qualify again under the same layout. A successful append alone
does not establish contact. The provider does not enumerate installed
shapes, report the touching hand or acknowledge a rendering frame.

For testing, save in human form on a disposable profile. The ordinary
player can resume an empty assignment or a complete reservation for the
same body and private receiver map. The next transformation requests a
full replacement. Loading does not certify that CBPC discarded anything.
Saves in Beast Form, partial maps, outstanding NPC reservations and
explicit provider sessions have no automatic recovery through this path.
Keep the optional scripts, skeleton and VR DLL from the same archive.

### Build and check

From the repository root use `python -B development/tools/build/build.py`
with the actions below. Use absolute input and output paths. Each action
accepts `--help`.

1. Run `vr-contacts` against the extracted core, both VR Body options, the
   original XP32 wolf skeleton, PyNifly and the stock provider directory.
   Keep the generated layout, tables, asset pins and Data folder together.
2. Configure the [native build](../tools/build/CMakeLists.txt) with
   `CLAW_VR_CONTACT_DIR` set to this output and `CLAW_BUILD_TESTS=ON`.
   Build `claw-vr-contacts`, `claw-vr-contact-tests` and `CLAWDistribution`.
   Large tables may be built with clang-cl and linked into the MSVC build
   using `CLAW_VR_CONTACT_LIBRARY`. Regenerate the library with each layout
   or header change. Use `CLAW_TRACE_VR_POSE_ACK=ON` only for diagnostic runs.
3. Run `check-vr-contacts` with the native test executable, the generated
   skeleton, PyNifly and MorphBench's application directory. Check all four
   profiles and the return to neutral before testing in VR.
4. Run `package-vr-contacts` with the layout, matching DLL, Caprica and
   Spriggit or the verified quest cache. Pass its Data directory to
   [the release installer](#release-installer). Test the resulting FOMOD
   with and without CBPC in separate profiles.
5. Follow the [VR checks](test/README.md). Use `replay-vr-contacts` with
   the diagnostic log and the same layout. This checks acknowledged
   geometry against the pose at capture. Evaluate live callbacks separately.
   A retained controller pose can overlap the player's own hand or forearm.
   Use an isolated NPC and a distant opposite hand for attribution.
