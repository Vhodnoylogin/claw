# VR 0.16.0 RC7 and RC7b — 2027-01-02

Autotest 0.9.0, Bridge 3.0.0, queued virtual VR, existing RC2 CBBE core,
VRIK and CBPC, no HIGGS or PLANCK. Installed the CBPC option 0.0.1
from each candidate through MO2. All 22 files matched the respective
manifests. Local archives have no Nexus IDs, so Bridge source identity
did not verify. No qualification of Standard or hardware input.

## Rejected RC7 (478a025)

20270102-024654-3886c2 completed 373 steps but failed the feature check.
Renaming the empty finger aliases in the distributed skeleton changed
its hash and invalidated the contact provider and rig admission.
The rig already renames those nodes during its player lease. Body size
remained 1.0 and contact status was zero. Never ship this archive.

## RC7b (46c2552)

VR SHA-256 04a3a3af7aab0552f32367d44429402ccbe05efa53b3dbe58dbca1e9bc422c96.
Only the two DLLs differ from RC6b. Original skeleton and admission restored.
Standing VRIK offsets 4/17 instead of 6/23, low endpoint still 2/7.
SE remains byte-identical.

### Posture

20270102-025640-52ce20, 373 steps. Size 1.10, contact status 4 or 8.
Camera height 127.75 to 68.46. Raw median camera minus third-person
node positions projected along actor heading, in engine units.

| Pose | Spine2 | Pelvis | Left foot |
|---|---:|---:|---:|
| Standing | 40.4 | 60.2 | 56.9 |
| Half | 58.5 | 78.7 | 76.3 |
| Low | 63.7 | 79.6 | 76.4 |
| Standing return | 42.2 | 62.1 | 58.7 |
| HMD -72 standing | 48.0 | 62.6 | 60.3 |
| HMD -72 low | 60.9 | 80.0 | 76.2 |
| HMD -72 return | 47.1 | 60.3 | 56.3 |

Do not accept this fit. Standing-to-low chest delta 23.3 exceeds
RC6b 15.39. The original query selected the hidden Rft alias, absent
during the lease. The next query uses the weighted right foot [Lft ].
Strict pitch check failed at deep (reported -70.93 versus expected
+70.93 degrees). No stereo occlusion or fur visibility conclusion.

### Paw input

20270102-030109-7bf128, 175 steps. Run paw_016.analyze on the run
directory. Both controllers reported masks 0, 4, 0, 8589934592, 0
at hold boundaries. Three frames per hold. Median angular difference
of local Finger10 vs open was 39.9 degrees left and 41.7 right on grip,
3.2 and 4.3 on trigger. Wrist rotation and game actions can confound
these measurements. The XF leaves remained static. This does not
establish independent finger curl with physical controllers.

### Re-entry and colour

20270102-030428-bbf8db, 143 steps. reentry_016.verify confirmed two
new worlds in PID 42280 (33–72 and 100–1487). All 13 diffuse paths
were stable including TimberDark/body.dds through two transformations.
Scripted human skin mask -12179943 reverted to -3755864 already during
the first cast. No inference about a persistent RaceMenu selection.
Frame 4450 failed inventory admission (30 shapes). The following four
samples at 4664, 4881, 5286 and 5691 matched the 21-shape female body.
The initial transition remains open.

All four sessions exited 0, saves unchanged, restored. Removed temporary
profiles and installations under separate queue tickets. The standing
offset trial was reverted after the negative posture comparison.
