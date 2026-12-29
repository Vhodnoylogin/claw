# CLAW SE gravity checks

The SE release build uses `CLAW_RUNTIME=SE` with the multi-target CommonLib
SDK. This omits VRPlayerRig.cpp, rejects the VR loader and forbids VR contact
tables. Build Release, then pass the CMake build directory as `--se-build` to
`prepare-core` along with the pinned template, split receipt, 7-Zip and stock
reader inputs. `package-core` checks both PE exports, the four FOMOD routes
and all 80 combinations of body families, OBody and gravity.

Both optional effects default to off. The player needs the matching stock
FSMP installation on Skyrim SE 1.7.104 for gravity. Abdomen uses two female
drivers or one male driver. Breast uses both female P1 drivers. No tail
motion XML, CBPC package or test observer is installed by this FOMOD.

## Offline

Run `python development/tools/build/build.py check-se-gravity --installed DIR
--sex female --abdomen --breast --skeleton FILE --morphbench APP --out FILE`
with absolute paths. Use the extracted MorphBench 0.11.0 app with its
adjacent launcher/vendor/io_scene_nifly and pass the corresponding animation
skeleton as `--hkx FILE`. Match switches to each resolved
installation. For a matched test-only control replace the gravity factors
with zero and use `--zero`. Use only the matching zero entries from
`claw/src/cpp/stock-fsmp/ROUTE-PINS.json`. Do not package control files.

Keep the resolved installation intact. The NIFs in `Character Assets` stay
static in every combination. The active references read the private
`CLAW/Gravity` NIFs and the ordinary TRI. Repeat the enabled selection with
`--fallback` to test the same installation without a provider. The resulting
reference selects the ordinary body and records the unused private files
and XML separately. The complete static and fallback surfaces must agree.

The reference checks the FSMP document and nominal limits. XP32 supplies
the breast frames. The mesh owns the abdomen guides. The test moves each
enabled driver down one unit independently at three morph settings and
compares MorphBench skinning to the packed support. This measures the skin
response to a known input. It does not predict the solver displacement.
Inspect the HKX identity and every joint's setup frames. An abdomen
`attachment_setup` assumes that the provider merges the branch under
`NPC Spine [Spn0]`. Confirm the live body independently in the game.
Use the [paired browser test](../../morphbench-plugin/README.md#se-gravity-preflight)
to check the same NIF and TRI with the packaged editor.

## 0.15.0 vertical damping

The [candidate measurements](../../claw/test/resources/physics/gravity-015.json)
pair in-game observations by player model and installed options. Look up a
run by ID in `runs` to see the selected XML, effective solver path, detected
damping and the fraction of vertices with complete skin data. In `gravity`,
compare the selected effect with its zero-gravity control. In `damping`,
compare against the earlier settings. Each `isolatedStep` replays the
player-scaled spring parameters measured in the paired runs. The `female`
and `male` entries in `bench` use the unscaled XML. For example, the lower
limit for the male abdomen was −8.362 GU in both runs and −7.4 GU in both
XMLs. Both measurements of peak speed come from Bullet.

Each solver comparison requires a complete set of world positions for
the selected vertices. The ordinary body can lack some bone transforms.
For inactive selections and the missing-provider control, compare every
selected point before skinning, require the same ordinary mesh and check
that the solver produced no steps or writes. Keep missing world positions
in the denominator of `positionCount`.

In the 0.15 SE installer, only the Z component of linear damping on the
spring constraints changes, from 0.65 to 0.8. Stiffness, travel, mass,
gravity factors, rigid-body damping and lateral damping stay unchanged.
The reader accepts both sets of pinned profiles. Every zero-gravity
control belongs to a specific damping profile and stays outside the archive.

For a matched comparison, start from the new installation with both
switches on. Keep the same DLLs, NIFs and human presets in every profile.
Use the corresponding 0.14.0 motion XMLs for the original damping profile.
Use the 0.15.0 XMLs for the new one and a copy with only gravity factors
set to zero for the control. Make a MorphBench reference for each first.

Build `development/claw/test/cpp/fsmp_spring_response.cpp` as a standalone
console program using the Bullet 3.25 include/bullet directory. Link
BulletDynamics, BulletCollision, LinearMath, Bullet3Common and any threading
libraries used by that Bullet build. For the static MD build on Windows,
compile with MSVC /std:c++20 /O2 /MD /EHsc and link tbb12 and tbbmalloc.
This test has no SKSE or game dependency.

Run `python -B development/claw/test/python/integration/spring_response.py
PROBE BEFORE_JSON AFTER_JSON BEFORE_DATA AFTER_DATA`. The isolated vertical
step load is 40 game units per second squared over six seconds at 60, 90
and 120 Hz. The test checks for less overshoot and a lower peak speed,
keeps at least 70% of the original response speed, and allows less than
0.001 game units of final drift. These bounds describe this bench only.
It omits skeleton motion, angular response, collisions and rendering.

Use `--baseline-report` with the old damping readback and `--zero-report`
with the new zero-gravity readback on the active run. Both measurements
compare the same weighted vertices against their live parents. Report
differences of medians separately from the isolated peak speeds.

At each observed solver step, match both ends of every spring to the
player's rigid bodies and the named joint pairs in the MorphBench reference.
Verify all six damping entries and spring flags, including the five axes
that stay at 0.65. Compare the live limits, stiffness, stop ERP, masses and
rigid-body damping across all three runs for the same actor. The runtime
can scale these numbers, so compare the matched runs in game units.
An XML file winning in the VFS alone does not prove its use by the solver.
To repeat the same isolated step test with the scaled mass, limits and
stiffness observed on the actual player, call `spring_response.py PROBE
BASELINE_REPORT ACTIVE_REPORT` without installation paths. This replays
the recorded parameters. It cannot reconstruct the player's animation.

For a replay without capture folders, run
`python -B development/claw/test/python/integration/spring_response.py PROBE --replay`.
The [paired controls](../../claw/test/resources/physics/spring-015.json)
retain the solver inputs common to the candidate, earlier damping and
zero-gravity runs. Each XML has its own digest and run ID. The probe
applies a 40 GU/s² load for six seconds at 60, 90 and 120 Hz. All 15
responses reduced overshoot and peak speed. The reduction in peak speed
was 9.57–11.49% on the female rig and 7.96–8.00% on the male rig.
The final positions differed by less than 0.0001 GU. These figures
describe the isolated model at measured scale. In-game motion includes
animation, changing pose and the rest of the solver.

## In game

Prepare the [private CLAW adapter](../../claw/test/python/autotest/README.md)
outside MO2. Keep Autotest Geometry 1.0.2 and the FSMP 1.0.0 observer for
active gravity in a separate profile of the shared SE test installation.
Pin both NIF pairs, player aliases, TRI, XML, skeleton, plugins and the
CLAW subject reads in the prelaunch VFS checks. For the missing-provider
control require an absent hdtsmp64.dll with the reader still present.
Use an owned save with a matching plugin list and a successful load event.
Direct console entry to QASmoke did not initialize the CLAW session.

For the 0.15.0 player matrix use the paired QASmoke ESS and SKSE files
identified by `FIXTURE` in [gravity_player.py](../../claw/test/python/integration/gravity_player.py).
These private inputs stay outside Git. Use a matching MorphBench reference
from the installed files and the paired editor's `catalog.json`. Run this
from the repository root for each sex and case, with a new output file.

```text
python -B development/claw/test/python/integration/gravity_player.py CASE REFERENCE CATALOG SCENARIO
```

Use `both`, `abdomen`, `breast`, and `static` for the four installer routes.
Use `zero`, `abdomenzero` and `breastzero` to test the corresponding active
drivers with only their gravity removed. The last control applies to the
female model only. For `baseline`, select both options and substitute
only the earlier XMLs with vertical damping 0.65. Use `offline` for both
options in game without the provider. The generator checks the selected
drivers and damping against the reference.
It does not launch anything. Check the generated scenario against the
matching disposable profile before the managed run. The female case
changes sex in the disposable world. Both cases use the vanilla spell and
advance its expiry only after sampling. Neither case saves the player.

For a custom fixture insert the steps from `claw/test/python/integration/gravity_scene.py REFERENCE --rounds 12`
after the player has transformed and the third-person model has loaded.
The default twelve rounds include solver samples only for active gravity.
Use `--names FILE` with a JSON map of reference shapes to their observed
inventory spelling if necessary. Run through the shared Skyrim Launch Queue. Require a
successful receipt, restoration and notice closure. Check the ordinary
return to human form and removal of the test keys.

`gravity_readback.py --managed FILE --manifest FILE --reference FILE --out FILE`
checks effective SKEE values bracketing the samples, mesh topology, binds,
weights and pre-skin positions. Each driver is compared to its own rest
transform under the parent in the same sample. First read back the zero
control, then pass its output to the active run with `--zero-report FILE`.
Require at least 12 distinct frames per surface and an independent downward
shift larger than 0.02 game units on the node, body and corresponding fur.
Unselected drivers with a complete observation must stay within 0.002 units.
Confirm the reader selects each private model once, writes only to selected
drivers and clears ownership on return. The fallback must leave the base
model in place and produce no solver writes.

For a missing provider, use `--static-report FILE` to compare with a
separate run of the same character and both options off. This checks
the ordinary NIF and TRI files, effective morphs, inputs, exact sampled
indices and pre-skin positions. It does not require a full world palette.

On a static mesh the engine can omit NiNode pointers. A vertex with any
unresolved influence still participates in the pre-skin test. It has no
reconstructed world position. Report `worldCoverage` separately. Never
discard those weights or substitute a previous render cache. Require the
full palette for active gravity. CPU reconstruction cannot establish pixel
visibility or contact.

## Longer transformations

Distinguish fast comparisons from a full-duration cycle. The fast scene
advances the expiry of the disposable Beast Form timer after measurement.
For a full cycle on each body, leave that timer untouched. Observe
`PlayerWerewolfQuest` and the expiry before, between and after two groups
of six samples. The quest can start while the expiry global is still zero.
For the first read, poll `GetValue` with a world guard and a bounded timeout
until it returns a positive value. A zero at the timeout fails the test.
Use a guarded read of the fixture's game clock to space
the groups. Keep reading effective morphs on either side of the entire
sequence. Require the same player, form, epoch, mesh paths and solver
throughout, and downward movement in each group against the matched
zero-gravity control. Confirm expiry stayed constant until reversion and
that the game clock reached it. Verify restoration in the reader log and
the original race, test keys and camera after reversion.

Autotest FSMP 1.0.0 stops collecting after five seconds without a read.
An initial `armed` response starts observation and supplies no measurement.
An additional `armed` breaks continuity, even when the game exits cleanly.
Keep the observation active during the gap with `gravity_scene.py
--solver-checkpoints DAY [DAY ...]`. Each ascending GameDaysPassed threshold
uses a guarded GetValue followed by an FSMP sample. Put the late quest and
expiry checks just after the final checkpoint, before the next geometry group.
Choose thresholds for the actual fixture and time scale. For example, with
an initial clock near 0.3517, expiry near 0.3863 and time scale 20, the test
uses `[i / 100000 for i in range(35200, 37301, 60)]` (36 checks, about
2.6 seconds apart). Inspect the actual monotonic intervals and solver steps.
Using these absolute values with another save can skip the gap or time out.
An inactive solver route does not need checkpoints.
