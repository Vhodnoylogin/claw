# CLAW 0.15.0 RC3 qualification

The SE and VR Body binaries came from `d876b5169d1c0454c20f6eb1e7370a047b064d73`,
including `dev/skse-compatibility` at `92042aba6038eb56dcb7eea467e5bed61fb5af7d`.
VR Contacts came from `e738ba9a13570d3ed4aef943475353e89b1b3789`.
The optional runtime is the only package member that changed since RC2.
The VR player scenario uses Geometry 1.1.2 from test revision `82a9211`.
This record covers the local candidate. The archive receipts describe the
build before game tests. Repacking the same compiled inputs reproduced
all three archives byte for byte.

| Installer | SHA-256 |
| --- | --- |
| `CLAW-0.15.0-SE.7z` | `eeafd0fc9f4b24db71db6f1f40b671661f47d4b6590e62bd15c1ba1f89587cb0` |
| `CLAW-VR-0.15.0.7z` | `e7825715bcd0de7131c9f511558cdcf5b382fe83e262e2e29e744fe70c042ecb` |
| `CLAW-VR-Contacts.zip` | `cd7d054cf97f0115f55146a4f1082320623582ccabb8f55be86ee4bf796d49a2` |

## Physical headset check · 2026-12-29 23:22 UTC

**VR Body failed the first-person view check.** After transforming, the player
reported feeling too short and seeing the view from inside the werewolf's body.
The cause and the size of any camera displacement remain unknown. The virtual
Vive observations below cannot establish fit in a physical headset.

- The player launched Skyrim VR in MO2 with the two separate RC3 archives above.
  The base used Vanilla for both sexes, with OBody and both SE motion options off.
  VR Body used the male mesh and supplied the winning `CLAWDistribution.dll`.
  VR Contacts and CBPC were absent. VRIK 0.8.8, RaceMenu AE 0.4.20.0 resources
  and RacemenuVR 0.5 were active.
- In Realm of Lorkhan, DevBench 1.43.0 observed a male Nord using
  `CLAW.VanillaMale.Weight1`. A single Beast Form cast changed the race to
  `WerewolfBeastRace` (`0x000CDD84`). CLAW returned status 2 and an empty
  error string. The player confirmed the transformation.
- Before accepting VR Body, compare eye height in the same standing pose before
  and after transformation. Check both eyes looking forward, turning, looking
  down and returning from the Journal. Confirm the body no longer obstructs
  the view in the physical headset.

## Automated coverage

Skyrim Autotest 0.6.2 used Launch Queue 0.5.1 and MO2 Bridge 2.6.5.
The private test profiles used the installed core or the same files from
`Skyrim-Autotest-0.6.2.zip` (SHA-256 `87499783f25fbe2fb84775822f870ebc1a86a9e0666360f4f589129cb55696ec`).
The latter kept the runner fixed across an update of the shared tools.
Both paths matched the executor hashes for each edition.

- Native tests passed for SE (28), VR Body (28), VR Contacts (29) and the
  universal build (28). The universal DLL is a test build. The installers
  use edition-specific DLLs. See [runtime checks](../core/universal-runtime.md)
  for loader inputs tested without the game.
- The offline package checks covered 80 choices per edition. The MO2
  installer dialog was outside the test. The test observers, diagnostic
  scripts, zero-gravity controls and saves are private test inputs.
- MorphBench 0.11.0 checked 14 SE profiles and 4,059 regions in 36 VR
  configurations before the game runs. These checks concern authored
  geometry. The live tests checked current models, registration and events
  separately.
- The native contact test exercised 239 simulated provider states across
  both player maps. It tracked installed regions separately from the
  saved map for each single survivor, all 16 combinations of retained
  groups and two mixed sets per model. It checked partial removal, full
  replacement without duplicate appends and the final detach.
- The same test exercised 1,015 refusal cases on the
  108-slot and 95-slot player layouts. Explicit refusals at initial
  placement allow up to four retries. Unknown replies, an interrupted
  transfer or a stale owner cannot acknowledge a pose.
- A separate comparison tested 8,192 combinations per revision against
  the same simulated provider. For both player layouts, split the slots
  by index modulo four. In each group keep none, the even or odd
  indices of the original group (before filtering unused slots), or all.
  Independently accept the first placement batch or decline every third
  entry starting at zero. Allow subsequent placements. The old transfer
  completed 256 combinations per model, the new one 2,401. All remaining
  cases stopped on a refusal after complete removal in that group.
  Every successful transfer matched the requested set exactly, with no
  duplicate appends. These counts describe the simulation only.

## Special Edition

Skyrim 1.7.104, SKSE64 2.3.1, DevBench 1.39.0, Geometry 1.0.2 and the FSMP
observer 1.0.0 ran against Faster HDT-SMP 4.1.1 No AVX or no provider.
The [SE checks](se-gravity.md) exercise each switch independently. Female
breast motion and both abdomen profiles used the solver. Selecting breast
motion alone on a male body left the ordinary model active. With both
options selected but no provider, all 111 female and 28 male pre-skin probes
matched the disabled installation. Missing world matrices stayed unresolved.

With both options enabled, the settled surfaces were lower than in matched
zero-gravity controls by 4.38–4.45 GU at the female chest, 3.33–3.46 GU at
the female abdomen and 1.96–2.17 GU at the male abdomen. These are CPU
skin reconstructions relative to the observed parents.

All four installed solver XML variants differed from 0.14.0 only in vertical
constraint damping (0.65 to 0.8). The isolated Bullet step at 60, 90 and
120 Hz reduced peak speed by 9.57–11.49% over 27 comparisons.
Final displacement differed by at most 0.000006 GU. Those rates describe
the test solver. No live frame-rate comparison was made.

For each upgrade, a separate process saved a bound human on 0.14.0. A new
profile on 0.15.0 loaded that exact ESS and SKSE pair. The family and both
controlled morph values survived. After saving again, clearing the inputs
and checking zero, loading restored both values without applying them
again. Each player transformed, supplied eleven solver samples and returned.
Against fresh 0.15.0 controls with both options selected, all morph values
and 160 female and 52 male pre-skin probes matched exactly. The maximum
absolute change in median vertical offset across sampled regions was
0.046777 GU.
This compares separately timed gameplay sessions.
The fast SE tests advance only the disposable Beast Form expiry after
measurements. Saving as a werewolf remains outside this series.

To generate the two scenarios, run [gravity_upgrade.py](../../claw/test/python/integration/gravity_upgrade.py)
with the both-effects reference, human catalog and a new scenario output
file. Run that scenario on the prior build. Verify its owned save pair,
copy the two files to a private fixture directory, then generate the
upgrade scenario with the same inputs, another output file and
`--pair <pin.json>`. The pin contains `saveStem`, `essSha256` and
`skseSha256` from the first receipt. Point the new runner's `fixture_dir`
at those verified files. Use separate disposable profiles, each with its
own version of the mod, and keep both motion options enabled.

## VR

Skyrim VR 1.4.15 (SKSE code 1.4.15.1), SKSEVR 2.0.12, VRIK 0.8.8,
DevBench 1.43.0 and Geometry 1.1.2 ran with a right-handed virtual Vive.
The Body-only profiles excluded CBPC. The Contacts profiles used CBPC
1.7.2 and the CBPC 1.0.0 observer. See the
[player checks](../../claw%20vr/test/README.md) for visibility, binding,
timing and coverage rules.

Both VR plugins list `CLAW.esp` as a master. For the file dependency,
a separate offline check compared the 0.14.0 and 0.15.0 base archives
after applying the VR overrides. It selected both SE motion options off
and checked 20 family and host settings for each sex with and without
Contacts (80 pairs). All installed paths matched. The only differences
were build metadata in CLAWDistributionNative.pex and, when enabled,
CLAWOBodySourceHost.pex. Skipping the compilation time and three source
identity strings gave identical PEX payloads. This comparison does not
cover either SE motion option or prove a VR launch on the 0.14.0 base.
The game tests used the 0.15.0 base.

- The player registered 108 female or 95 male regions. Each of the
  14 Journal cycles went from the full set to zero while
  hidden and back to the full set after the menu closed.
  Two female starts with an empty list recovered in 1,206 and 1,237 ms.
  In each run CBPC declined 27 placements on the first attempt and
  one on each of the next two attempts.
  In the male six-cycle test, the first two batches encountered 24 and
  one explicit placement refusals. Registration recovered in 708 ms.
  On return to human form, CLAW retired a pending transfer 1 ms after it
  released the rig. It had 21 confirmations and no negative or unknown
  responses. This late result did not reactivate the old receiver. All
  24 human samples matched and the final status held the 95 indices.
  Across five sessions a transfer was revoked 1–2 ms after rig release.
  The original player binding was inactive and all 24 checks of the
  restored human succeeded in each of those sessions.
- During the last second of five alternating far and near holds, the target
  node received [0, 2, 0, 3, 0] callbacks on the female player
  and [0, 3, 0, 3, 0] on the male player. After a process restart
  with an existing save, the counts were
  [0, 2, 0, 2, 0] and [0, 3, 0, 3, 0] respectively. Overlapping
  observer windows were matched by sequence. This measures delivered
  events, without claiming a list of active colliders inside CBPC.
- Human saves loaded before the first transformation and after a complete
  return. Both bodies also used the latter pair in a new process. Status
  10 in human form means retained indices with no live wolf receivers.
  The next transformation recovered the full set.
  Stored indices reserve the old slots during renewal. Removal and placement responses were checked separately. CBPC does not expose a list of live indices. Held touch events served as an independent check. No repeat captured an initial placement refusal with a full reservation. The dedicated native simulation exercised that branch separately.
- Four accepted restarts repeated the earlier scenarios with the same
  ESS and SKSE files. Only the CLAW DLL changed among 130 female and
  114 male file conditions. Accepted runs include three repeats of the
  female failure case and one male control. All three registration samples in
  each process were full. Each set of five holds produced the expected
  pattern on the chosen receiver. Counts by run for the female tests
  were [0, 2, 0, 2, 0], [0, 3, 0, 2, 0], [0, 2, 0, 2, 0].
  The male test had [0, 3, 0, 3, 0].
  Timing can differ between processes. A successful repeat alone cannot
  establish which provider response will be seen at the next startup.
  In the male repeat, CLAW declined four cleanup requests with token 0
  before the first published pose. The last was 262 ms before that pose.
  These requests stopped before dispatch to CBPC. Three pose samples and
  five hold samples in the same generation all confirmed 95 regions.
- 56 OpenVR mirror pairs covered the two eyes during held poses.
  The two previously qualified Body-only controls used the unchanged
  Body archive. All 24 PNGs matched the original capture digests. Repeating
  their per-eye comparisons reproduced every patch count and shift. We
  used the corresponding body and eye for the Contacts comparisons.
  Looking forward could leave the paws below the frame. At 25° down both
  paws were visible. Two eyes may come from different frames. This does
  not qualify headset fit, left-handed play, HIGGS or PLANCK.
- The separate male NPC in `20261229-232942-b7b70f` used 120 regions. All 112 CPU
  probes matched the mesh with `CLAWTorsoGirth=0.125` within 0.0001 GU.
  The seven device samples from
  `contact_scene.scenario(..., observe_holds=True)` matched the commanded
  poses. In the final second of each hold the three target nodes each
  received three events. The four far controls were silent. The probe
  used the active FormID `0x0E000901`. Resolve the local ID `0x901` in
  `test_CLAW_CreatureMotion.esp` against the actual plugin order. Keep
  the runtime GetFormFromFile assertion before the first NPC command.

## Runs

The table lists accepted player tests only. Each game exited normally
with code zero. Original saves were unchanged, restoration returned no
errors and the queue closed for all sessions, including exclusions.

| Check | Female | Male |
| --- | --- | --- |
| SE, abdomen | `20261229-165046-9c457f` | `20261229-165250-6e4dcd` |
| SE, breast | `20261229-165434-876e05` | `20261229-165632-45efff` |
| SE, both | `20261229-163955-4daab6` | `20261229-164153-300d59` |
| SE, no provider | `20261229-170130-5884c8` | `20261229-170308-1f470b` |
| SE, both off | `20261229-165814-cd1369` | `20261229-165951-749c2d` |
| SE, no gravity | `20261229-164347-bad401` | `20261229-164540-6f9552` |
| SE, source save on 0.14.0 | `20261229-202233-bda6d1` | `20261229-203428-c2ee05` |
| SE, import on 0.15.0 | `20261229-205808-208027` | `20261229-210124-0e90f9` |
| VR, Body alone | `20261229-172136-5aa6c3` / `20261229-175421-71e400` | `20261229-172645-0b95da` / `20261229-174700-368339` |
| VR, touch | `20261229-225736-ce12d4` | `20261229-230246-1feeb3` |
| VR, view sweep | `20261229-231531-b3bb91` | `20261229-232114-5008cd` |
| VR, six Journal cycles | `20261229-221316-e0796d` | `20261229-222147-d73774` |
| VR, load before transforming | `20261229-230936-1e8c99` | `20261229-225046-a70538` |
| VR, load after returning | `20261229-215329-3eafd9` | `20261229-220140-ac7762` |
| VR, restart | `20261229-223208-23baf2` | `20261229-223837-cb8e87` |
| VR, prior save replay | `20261229-211503-5fc9ad` / `20261229-214236-9017d3` / `20261229-214810-42c52f` | `20261229-213113-48d768` |

## Exclusions and stability

The current archives had 15 SE and 25 VR starts with verified exit code zero.
One VR start missed the normal menu exit deadline.
These counts include tests on the unchanged base packages before the
optional contact update. For earlier VR files there was one crash in
16 starts. The older 0.14.0 source profiles had a separate exit
failure. These observations apply only to this test setup.

- `20261229-164727-fb1976` missed four FSMP observer notifications.
  The same inputs passed on `20261229-165046-9c457f`.
- `20261229-170700-553115` stopped before gameplay. Geometry 1.1.1
  still expected Autotest.cmd. Geometry 1.1.2 accepts the installed
  run.py layout without a placeholder.
- `20261229-173150-5e3069` failed the combat guard before a touch sample.
- `20261229-183510-ea9bcb` crashed while waiting for human form after
  six Journal cycles. CrashLogger identified `XAudio2_7.dll+0043F09`.
  Both SteamVR logs recorded device removal and a default playback change
  in the same second as the crash filename. The cause is undetermined.
  The identical 361 steps and 130 file conditions passed on
  `20261229-185543-2ce748` with no such audio notifications.
- `20261229-195109-a3b648` on RC2 restored the old index reservations.
  CBPC declined the first 27 placements and two cleanup attempts.
  The first bank check saw status 6. A later offer succeeded after
  4,647 ms. The earlier retries only covered an empty ledger. RC3
  tracks explicit placement refusals separately from reserved indices,
  probes one slot and verifies removal and replacement of the entire
  group. It retains unresolved indices for cleanup.
- In `20261229-201052-e56d70` on 0.14.0 the 26 actions succeeded, but
  six camera pulses left the same crosshair reference. The menu exit
  request was withheld and the game later exited with 0xC0000005.
  The cause of the crash is unknown. The successful source scenarios
  turned the player away **after** saving. No failing run supplied
  a save to the upgrade tests.
- `20261229-212044-847555` reached all five touch windows on the male
  save. GetRace returned WerewolfBeastRace in 145 calls. The last 73
  showed both Journal Menu and Console Native UI Menu from 90.58 s
  through 179.66 s. The script did not open either menu. Their origin
  is unknown. The 180 s wait expired. The game closed normally.
  The repeat used the same save, 321 steps and 114 file checks.
- `20261229-212751-b085dc` stopped in VRPlayroom01 before the save was
  loaded. All 111 menu reads showed Console Native UI Menu. The source
  is unknown. The menu return deadline expired with no termination
  summary. Two later process observations verified exit code zero for
  the same process. This does not establish a normal menu exit.
- `20261229-224500-fddc27` loaded a human save before transforming.
  Three checks found all 108 contacts. At the start of the return wait
  the player was alive, out of combat and had 150 health. Enemy meters
  appeared 68.95 s into the wait. At 122.82 s the observer received a
  second preLoadGame event (frame 9146). The script requested one load
  before transforming. The cause of the second load is undetermined.
  The world guard stopped the test. The game exited normally.
  With the same 289 steps, 130 VFS checks and DevBench settings,
  `20261229-230936-1e8c99` returned to human form. The morph was
  0.25 before reset, 0 after reset and 0.25 after loading.
- `20261229-232644-9415d7` stopped before positioning the NPC. The game
  returned plugin index 0E instead of 0F. The repeat used that index
  with the same 116 VFS checks. No event samples from the failed
  lookup contribute to the results.
