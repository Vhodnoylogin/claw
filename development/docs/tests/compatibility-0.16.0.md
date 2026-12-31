# CLAW 0.16.0 compatibility

## RC4 VR review

The [RC4 results](../../claw/test/resources/compatibility/vr-reselection-016.json)
record the release archive hashes. The only changed installed file from
RC3b is the CBPC choice of CLAWDistribution.dll. Character creation can
change sex after CLAW first observes the player. Morph selection already
followed this change. An earlier contact registration still compared
the new sex with the initial one and rejected the actor.

With the same 176-step scenario, female CBBE maximum input and CBPC
1.8.2, RC3b recorded zero callbacks. RC4 logged the initial binding
update and received 355 callbacks across all nodes. The original male
hand path touched the chest during only one of the two scored near
holds. Neck events were present in both. Slot status 8 means busy and
4 means accepted. Neither is a substitute for a delivered event.

Use height_016.contact_report(folder) for the original female path,
interaction_report.analyze(folder, "cbpc", "1.1.3") for the male path,
and height_016.analyze(folder, True, True), rigid_neck(mesh, tri, folder,
True, True) and contact_report(folder, True) for the combined trial.
The latter moves the probe lower and closer to the midline. Score the
last second of each hold. The observer was a separate test tool with a
private manifest pinning cbp.dll. No installed product file was patched.

The RC4 male chest control returned 0/3/0/3/0 held callbacks. The
441-step combined female session repeated the crouch heights below and
restored the human calibration. Breast P1 excursion in parent space
was 10.39 GU left and 10.38 GU right. At level pitch and 1.78 m HMD
height, maximum estimated forward depth reached 9.09 GU. Both upward
tilts kept the sampled neck points behind the camera plane. No stereo
visibility verdict follows from these measurements.

Exclude the combined trial's contact score. Its observer missed events
93�97 and 343�363. The separate chest_control() uses two intermediate
reads per hold and a lower, lateral probe. Validate with
contact_report(folder, checkpoints=True). The original diagnostic and
the dedicated contact score are separate. The dedicated female probe
recorded 0/2/0/2/0 chest callbacks with 425 contiguous events across all
nodes. The male control had 373 events across all nodes. All four RC4
sessions closed normally and left original saves unchanged.

## RC3b VR review

The [receipts](../../claw/test/resources/compatibility/vr-motion-016.json)
cover the CBPC choice on Skyrim VR 1.4.15 with CBPC 1.8.2. Bridge resolved
FOMOD 0.0.1. All 22 installed payload hashes matched. Bridge's Nexus
identity checks remained unverified for this local archive. The core is
byte-identical to RC2.

Two female CBBE trials used maximum Breasts, a virtual HMD and tracked
controllers. Both restored the original human settings. In both runs the
camera height above the actor root went from 127.75 to 99.26 to 68.46 GU
and back when lowering the headset from 1.65 to 1.28 to 0.88 m and returning.
Height was unchanged when pitching up. The second trial also pitched down.
Maximum pairwise change in each Breast P1 position relative to PreBreast
was 7.82 GU in the first run and 10.23 GU in the second. These measurements
do not assess visual quality or isolate solver motion from animation.

Use height_016.analyze and rigid_neck with control=False for the first
trial and True for the second. The latter reconstructs 805 rigid vertices
from the female Body_1 NIF, TRI and sampled neck transform. At 25 degrees
up they remained behind the estimated camera plane. Raising the HMD
vertically to 1.78 m at level pitch put some points up to 8.54 GU ahead
of that plane. This does not establish visibility. Blended vertices,
occlusion, the two eye projections, near clipping and prolonged walking
still require inspection. Keep CLAW-006 open.

## RC2 results

The [RC2 receipts](../../claw/test/resources/compatibility/rc2-016.json)
identify the exact pair, installation choices, active plugin order, VFS
providers, archive hashes and exclusions. Run `check_rc2_016.py --archives DIR`
from `development/claw/test/python/integration` to check the pair and the
scenario identities. This checks the evidence record without launching the game.

Five SE and eleven VR sessions completed 1,853 steps. The early material
sample below is a diagnostic. All sixteen closed normally and all saves
were unchanged. Four other attempts are excluded. One failed preflight
before queuing, two stopped before SKSE dispatch and one ended at a
malformed camera probe. All admitted attempts restored the test setup.

Only the core changed from RC1. Seven files changed, including the coat
mapping, four motion configurations, the matching FSMP reader and the
installed readme. The two ESPs are byte-identical to RC1. Wrye Bash 315
read both RC2 headers at Form 44 and flagged the four 0.15.0 controls.
The VR archive retained the same SHA-256. Earlier compatibility results
below are labelled by candidate.

- **SE movement.** In 3BA and HIMBO runs, four commanded 45-degree turns
  per character produced measured changes of 37.44вЂ“51.68 degrees on the
  parent spine, always in the commanded direction. The difference includes
  animation. Each run provided 40 post-turn observations with the expected
  live FSMP 4.1.1 constraints. The [stop comparison](../../claw/test/resources/physics/settling-016.md)
  isolates horizontal settling and checks unchanged vertical response.
  Only that comparison measures the improvement over RC1.
- **Coats.** The existing ten optional sets now produce 62 regional
  combinations in the mapping test, up from 43. The male SE character
  retained Timber on the body and Valley Brown on the head after reloading.
  The settled female SE and male VR trials retained Timber. All 13 managed
  diffuse paths and live resource names matched before and after load.
  Separate SE and VR profiles omitted the 90 optional diffuse files. All
  13 surfaces used the base Elegant materials. An early female SE reading
  had the intended resources before all material leases were established.
  It is recorded separately from the settled test.
- **VR body.** The same standard installation selected 22 male and 21 female
  shapes. With CBBE `Breasts` at 0 and 1, all 12 sampled vertex displacements
  matched the shipped female TRI within 0.000005 game units. In both runs
  the camera stayed at 127.75 units above the actor root. With both hands
  forward, the world camera angles were 0, в€’58.43 and в€’74.09 degrees.
  These readings use the VRIK player body and camera in engine space.
  They cannot establish sight lines, clipping in each eye or comfort
  through a physical headset.
- **Touch and reactivation.** In the dedicated CBPC run, the chest receiver
  produced 0/3/0/3/0 callbacks in alternating far/near holds. In the two-cast
  run it produced 0/2/0/3/0 then 0/3/0/3/0. Counts use the last second of each
  hold. World Observer recorded at least one pose inside each interval and
  one immediately before it. Both tracked controllers matched in engine
  space within 0.001 units. The full observer windows contained 397, 0, 961
  and 0 callbacks. The human windows contained no werewolf events and all
  six VRIK settings returned to their initial values after each cast.
- **NPC interaction.** The game loaded HIGGS 1.10.10, PLANCK 0.8.3 and CLAW.
  HIGGS reported the intended NPC head only on the three grip samples.
  During the hold, Y changed by +13.75 units at the controller, +9.27 at the
  head and в€’0.53 at the pelvis. Both release samples had no grip.
  This verifies the combined setup for this action. It does not isolate
  PLANCK's individual contribution.

The active test profiles reused installed dependencies. The inventory marks
inputs without a separate source archive, including generated output, local
test tools, VRIK calibration and the existing SE SKSE scripts. Archive hashes
for those inputs were unavailable. The measured profiles and runtime file
hashes define the scope of these checks. The physical headset review remains open.

## RC1 coverage

Tested on Skyrim SE 1.7.104 and Skyrim VR 1.4.15 using Autotest 0.9.0,
Bridge 2.7.0 and the shared queue. VR used virtual controllers. The
[run inventory](../../claw/test/resources/compatibility/rc1-016.json)
identifies both archives, installer choices, active plugins, winning files
and the reason for every exclusion. Run `check_candidate_016.py --archives DIR`
in `development/claw/test/python/integration` to check the hashes and scenario
identities. The [installation notes](candidate-0.16.0.md) cover migration limits.

The main series had 31 requests. Eight SE and 15 VR sessions yielded
measurements across 2,364 steps. These include conflicts and diagnostic
controls. Each measured session exited normally. All requests closed with
restoration verified and saves unchanged. Eight requests were excluded.
One SE session crashed during exit (0xC0000005). Two subsequent sessions
closed normally. The cause of the crash remains unknown.

## Player guidance

The first four rows describe RC1. The final row includes the RC2 game checks.

| Mod | Observed result | Recommendation |
| --- | --- | --- |
| Growl 3.7.2 | In both games, selecting Werewolf retained the CLAW coat and the character returned to human form. SE recorded 49 physics observations. VR retained the 1.10 body scale. | Load Growl before CLAW. Werebear support was outside the test. |
| Moonlight Tales Mini 1.25 | Its default appearance 16 equipped its own body. CLAW could not find the expected shapes in SE. VR had zero matching inventories across five samples. | Avoid combining the default appearance with CLAW. A separate control setting the appearance global to zero recovered the CLAW body in both games. The ring menu route is unverified. A compatibility option could leave body selection to CLAW. |
| OBody NG 5.2.2 | SE assigned two different HIMBO presets to an eligible wild NPC in separate games. All seven RaceMenu reads per game matched. In VR the provider was waiting in the initial world. After reload a human NPC received CBBE Strong. | Use the built-in host. VR assignment to wild werewolves remains unconfirmed. |
| Earn Your Shape 0.4.0 | The current human arm morph changed from zero to 0.008810 and 0.035469 and returned to zero after rollback. Beast biceps and triceps followed the latest value in both games. | The existing game interfaces suffice for this case. SE used 3BA, VR used the CBBE configuration. |
| OStim Standalone 7.5.2a and VR 7.5.2a-2 | Both RC2 players transformed and returned while OStim was running and idle. | Ordinary transformations worked in the tested profile. No scene support, OCreatures or third-party mesh substitution was tested. |

Growl and Moonlight Tales Mini were installed and loaded separately before
`CLAW.esp`, followed by `CLAW - VR Body.esp` in VR. OBody loaded after the
CLAW plugins. The two CLAW archives each contain one ESP. Wrye Bash 315 read
Form 44 for the headers and armor addon 000CDD87. All four old ESPs triggered
the control warning. The 40 core and two VR installer projections are
offline coverage. The inventory identifies the selections actually installed.

## RC1 VR measurements

- One installation selected 22 male and 21 female shapes at five samples per
  character. With controllers lowered, both wrist nodes stayed about 3.5 game
  units above the corresponding controller nodes in standing and crouched
  poses. This measures tracking. Fingertip contact and the view with a large
  female chest in a physical headset still require inspection.
- Both cycles restored human VRIK 0.8.8 settings. Separate in-process loads of
  disposable human and beast saves retained the corresponding geometry, hand
  positions and settings. The beast coat also matched before and after load.
- The CBPC 1.7.3 observer recorded 429, 0, 908 and 0 callbacks across two
  beast and human cycles. Overlapping reads covered each recorded sequence.
  Near and far chest controls yielded 0/4/0/3/0 and 0/3/0/3/0. One callback
  does not necessarily represent one distinct physical collision.
- HIGGS 1.10.10 and PLANCK 0.8.3 registered a grip on the NPC head in three
  consecutive samples and then a release. During movement the head moved
  9.03 units along Y, the pelvis moved в€’0.02 and the controller moved 13.75.

## OStim evidence boundary

[The archive check](../../claw/test/resources/compatibility/ostim-files-016.json)
covers the union of all FOMOD destinations, including renames and folders.
OStim has 8,933 distinct destinations. The two CLAW packages together have
69 for 0.15.0 and 68 for each candidate. No destination or plugin record
intersects OStim. The male NIF
retains a hidden shape named `genitals`. The four body TRI files per version
contain no `CLAWCrotch*` controls. CLAW supplies no dedicated scene support.

To reproduce, run `ostim_files_016.py` with Python 3.11+, NumPy and 7-Zip.
Pass the Standalone ZIP to `--standalone`, the VR overlay archive to `--vr`,
the CLAW archive directories to `--published`, `--rc1` and `--rc2` and a scratch
directory to `--work`. The checker validates the eight archive hashes first.

[One additional startup](../../claw/test/resources/compatibility/ostim-startup-016.json)
was excluded from the main series. The game returned the expected quest
at FE000801. An incorrect assertion expected FE001801. The session ended
normally after 13 completed steps. RC2 used the corrected `ostim_016.py`
scenario with Pandora 5.0.0-beta output and Dyn FNIS AA functions 3.1.1.
Both sessions resolved the quest by plugin and local form, verified that
it was running and read matching DLL and API versions (0x07050021).
The observed thread count was zero before transformation, as a werewolf
and after returning. No scene was requested. OCreatures was absent.
Neither CLAW package has a dependency on OStim.
