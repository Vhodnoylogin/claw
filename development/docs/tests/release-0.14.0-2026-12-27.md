# CLAW 0.14.0 SE verification

The tested installer is `CLAW-0.14.0-SE.7z`, SHA-256
`9d2202f47db20acaab316ab990bba5f9131f2f50f15e79104f2308dde39565b2`.
The build receipt predates testing. Its original `gameQualified: false` field
describes that point in time. The following checks used this exact archive.

## Package and offline checks

- Repacking the retained binaries and inputs from the release sources
  reproduced the 137-file archive byte for byte. A fresh MSVC SE build
  passed all 28 native tests. The shipped DLL is the one used in game.
- All 80 combinations of the two body families, OBody setting and gravity
  switches resolved as expected in the offline MO2 API Bridge comparison.
  The 2.3.8 planner agreed on the same 80 explicit selections. The current
  comparison also rejected 320 invalid selections. The native MO2 installer
  dialog was outside the test.
- Relative to the retained 0.13.0 build input, the assembled body and coat
  matrices preserved the 2,039 ordered rule occurrences across the ten
  family combinations and coat index. The same 0.14.0 evaluator returned
  identical results for 160 paired checks. ESP and PEX files were unchanged.
- [MorphBench and runtime procedure](se-gravity.md) distinguishes authored
  joint frames, skinning and observed motion. Zero-gravity XMLs were private
  controls. The installer has no control profiles or diagnostic observers.

## Player measurements

The December 26 series used Skyrim SE 1.7.104, SKSE 2.3.1 and either
Faster HDT-SMP 4.1.1 No AVX or no provider. The player used 3BA 2.48 or
HIMBO 5.8 at weight 0.75. The 19 accepted runs include two full timed
transformations. They yielded 912 geometry samples and 204 solver readings.
The table shows median body displacement in game units against a matched
zero-gravity control. Negative readings are downward. Each window covers
six frames. The second window starts at least 86 seconds later for 3BA
and 82 seconds later for HIMBO.

| Body | Driver | Early | Late |
| --- | --- | ---: | ---: |
| 3BA | Left breast P1 | -4.374 | -4.433 |
| 3BA | Right breast P1 | -4.372 | -4.433 |
| 3BA | Abdomen | -3.524 | -3.544 |
| 3BA | Lower abdomen | -3.381 | -3.391 |
| HIMBO | Abdomen | -2.365 | -2.365 |

Both timed cycles returned to human form, released driver ownership and
exited normally. The original saves were unchanged. Without FSMP, selected
CPU vertices matched the static route. Some static bones lacked resolvable
world transforms. Of the 912 geometry samples, 192 were partial. Only
resolved points contributed to the world-space comparison.

Two further attempts were excluded. In one, the gap between solver reads
exceeded the observer lifetime. In the other, the scenario read a zero end
time before the quest timer was ready. A subsequent window-close fallback
ended in an access violation of undetermined cause. Repeated tests kept
the observer active, waited for the timer and returned to first-person
human form before normal shutdown.

The results cover the tested player configurations. They do not establish
NPC motion, OBody behavior, every preset or runtime, other FSMP builds,
or pixel-level visibility. VR is outside this release.
