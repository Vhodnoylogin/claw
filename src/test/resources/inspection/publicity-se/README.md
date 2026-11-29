# SE reference photos

These nonshipping scenes use the same lit wall bay in QASmoke. One copy
of each actor stays human. The second starts as an identical human and
transforms after the source readback. The camera and standing marks remain
fixed across the series. The script hides the HUD for capture and restores it
before the standard session shutdown.

## Automatic coat colour

The [regional coat fixture](../regional-coats/pairs.json) supplies the four
stock Nord bases in a two-by-two design. The saved photos follow fixture order.

| Photo | NPC | Skin group | Hair group |
| --- | --- | --- | --- |
| `coat-01.png` | Olda | Medium | Dark |
| `coat-02.png` | Idgrod the Younger | Pale | Dark |
| `coat-03.png` | Argi Farseer | Medium | Blond |
| `coat-04.png` | Angi | Pale | Blond |

Compare 01/02 or 03/04 for skin. Compare 01/03 or 02/04 for hair. The runner
confirms both copies' actual human colours and both material path fields
around each capture. The torso uses the skin-selected pattern. The head
and fur use the hair-selected pattern. Some patterns share individual DDS.
Idgrod is also photographed with only the room lights, with a single
neutral fill, and with all three fills. The applied coat and camera are
checked again in every lighting state.

For the 0.11.1 automatic black restriction, run the `black-gate` case with
`PublicityScene(session, appearance, black_gate=True)`. Use the paired
skin/hair inputs above and admit Anwen's Redguard base and race too. Olda and
Idgrod must use Valley Grey on the head and fur. Anwen has the same dark hair
and a deep skin tone, and must retain Valley Black. No actor in this case
receives a manual coat selection.

## Full coat gallery

Use a fresh release profile and QASmoke bootstrap with only Angi's base
(`0x000CAB2F`), the Nord and WerewolfBeast races, and the guarded `morph_race`
binding admitted. Call `PublicityCoatCatalog(session, appearance).run('coat')`.
The scene retains Angi and her twin for all entries. The twin returns to
human form between entries, receives the next coat, and transforms onto a
fresh wolf model. Live material swaps can darken the old model even with
the correct texture bindings and fixed room lights. The gallery uses one
neutral fill throughout and restores the original lights after capture.
Each frame checks the requested and applied choice, the bound material paths
on twelve surfaces, the new model identity, and the camera and subject marks.

The shipped Randomized provider offers ten canonical entries. To photograph
all 34 original Elegant Replacer 2K 2.1 patterns, prepare the owner-supplied
archive using `src/main/python/build-tools/coat_library.py`. For the disposable
profile, use `compact_replacer_library(library)` for `CoatLibrary.xml` and
`replacer_catalog_mapping(base_mapping, library)` for `CoatMapping.xml`.
The compact projection keeps the original DDS paths, sizes and hashes within
the existing runtime XML limit. The test mapping assigns each original its
own material, including Gold, Ginger and Amber. The configured discrete
palette keeps the render on the original-colour shader path for manual choices.
Keep both XML projections, the installed original textures and captures local.

## Human skin and hair references

Use `human_palette()` from `publicity_human_palette.py` to admit the exact
nine base IDs and their races plus WerewolfBeast in a fresh session. Call
`PublicityHumanPalette(session, appearance).run()` after QASmoke bootstrap.
It photographs five skin tones with identical dark hair, three hair colours
with identical medium skin, and grey versus platinum with identical fair
skin. There is one fixed portrait mark, camera and neutral fill. Before and
after every frame the runner verifies source RGB and actor and camera state.
The `claw-human-palette.json` receipt distinguishes material RGB from the
lit pixels of a screenshot.

## Selected Elegant combinations

The [review fixture](elegant-review.json) records the owner-reviewed donors,
the active combinations and the rejected combinations. The return trials are
separate from the proposed palette. Run
`PublicityElegantReview(session, appearance, batch).run('coat')` after the
same QASmoke bootstrap. Run the `main` and `gisli` batches in separate
disposable sessions. Use `review_pairs(batch)` to admit the exact bases and
human races for each batch, plus WerewolfBeast. The seven pairs in `main` use
fourteen of Autotest's sixteen actor slots.

Use `review_projection(original_library)` from
`publicity_elegant_review.py` to build the two review XMLs from the complete
original 2K Replacer catalog. Stage these XMLs and the default `CoatMatrix.xml`
in the disposable profile. The generated catalog contains original file paths
and hashes. It does not create or copy DDS files. The whole-coat override is
set before each transformation. The Ysolda case uses Brown ALT for `head.dds`
and Maned for the fur. The Anwen comparisons keep the same head and fur and
change only the body. Before and after each capture, the scene verifies all
twelve materials and records their alpha. A neutral fill stays fixed for the
whole series. Original files and captures stay local.

For the separate red hair study, call `build_hair_fixture(master, target)` in
`publicity_red_hair_review.py` with the installed `Skyrim.esm` and stage the
generated `test_CLAWAnwenRedHair.esp` in a disposable TEST SE profile. Keep
the standard Randomized coat mapping, and admit only the base and race from
`red_hair_pair()` plus WerewolfBeast. Extract Anwen's stock `FACEGEN` member
from the installed `Skyrim - Meshes0.bsa` and use `build_hair_facegen(source,
target)` to update its baked hair colour. Stage it at `FACEGEN` in the same
disposable profile. The fixture keeps the stock skin and mesh geometry. Run
`PublicityRedHairReview(session, appearance).run('coat')` in QASmoke. The run
checks both actors' rendered human colours, then verifies the automatically
bound original-body and hair-region textures after both transformations of
the same reference.

For the automatic palette, use the original Elegant library and the two XMLs
generated by `coat_library.py reviewed-profile`. Admit the actor bases and
races from `automatic_pairs()` plus WerewolfBeast in `publicity_automatic_palette.py`.
Keep the Anwen test ESP and FaceGen, then run
`PublicityAutomaticPalette(session, appearance).run('coat')` in QASmoke. It
checks Aia, Ysolda and Anwen against the original DDS on all twelve surfaces and
compares the choice across two fresh werewolf models of each reference.

## Light-coat morph transfer

Use the same stock NPC and measured weight within each family. Hod exercises
HIMBO belly, shoulder, bicep and tricep transfer. Angi exercises CBBE chest,
hips and legs. The baseline starts at zero for each tested slider. The expressive
variant applies the declared human values to both twins before transformation.
All wolves explicitly use Valley White. The front and profile shots share the
camera and standing marks, with a different subject heading. The runner checks
the selected CLAW matrix and reads each declared output through CLAW and RaceMenu.

Use `PublicityMorphSeries(session, appearance, coat).run_series(family)`
for the continuous comparison. It preserves the same two references
and takes front and profile views at zero, half and full stimulus. One
twin returns to human form before its next RaceMenu edit. The runner
requires actual human status and verifies that CLAW's own wolf key was cleared
before editing. `family` is `himbo` or `cbbe`. Choose a canonical coat ID from
the full gallery and hold it for the entire session.

### Female silhouette comparison

Use the `cbbe` series with Timber for both trials. Run once with the release
assets. For the second run, generate a TRI from the pinned v4 repaired inputs
using the same expressive recipe and fixture vectors, and supply
`--breast-profile src/main/resources/recipes/expressive-breast-profile-v1.json`
to `expressive_body.py`. Stage only the resulting `femalebodywerewolf.tri`
over the same release in the disposable profile. The trial reduces lateral
growth and increases forward projection at the same breast-morph value.
Compare matching front and profile frames at 0%, 50%, and 100%. Keep the
same NIFs, coat, light, human body and matrix. The profile is an explicit
build option. The standard v4 pipeline still reproduces the pinned carrier.

### Female breast amplification

Starting with the depth-biased TRI from the previous section, run
`python src/test/python/photo_comparison/amplify_breast_trial.py <source-tri> <new-tri>`.
Stage the result in the disposable profile. This multiplies the stored
`CLAWTorsoBreastSize` displacement by 2.5 on the existing `head`, `body` and
fur shapes and preserves the other morph records. The release carrier and
matrix remain the scene inputs.

Invoke `PublicityBreastAmplification(session, appearance, coat).run_series('cbbe')`.
Keep Timber and the same camera for each frame. Vary only the human `Breasts`
slider and read the corresponding wolf coefficient from CLAW and RaceMenu.
The amplified TRI at coefficients 0, 0.4 and 1 produces neutral, reference
and 2.5× displacement respectively. The extreme geometry is a diagnostic input
for this scene.

### Female breast candidate

Stage the depth-biased TRI from the silhouette comparison and the current
`MorphLinks.xml`. Use `PublicityBreastCandidate(session, appearance, coat)`
with `run_series('cbbe')` to capture zero, moderate and high human breast
morphs. At a human `Breasts` value of 0.4 the candidate produces 0.7098077 on
the wolf. The 0.11 matrix produced 0.638826928 at the same human input.
The high input reaches the shared evaluator limit of 1.0.
The current depth-biased TRI adds 75% forward displacement relative to the
first +25% response candidate, with the same lateral and downward shape fields.
Compare equal slider values with the same coat and camera and with physics off.

### Female breast gravity comparison

Use `BreastGravityScene` with the same TRI, Timber coat and CBBE matrix. The
two human `Breasts` inputs are 0 and 0.8 at actor weight 50. Confirm the two
wolf outputs of 0 and 1, verify the active Body32 XML and sample both P1 joints
after the profile pose is held. Run the tail-only installer plus the two
XMLs produced by `breast_gravity.py`. The two gravity-test XMLs differ only
at the breast gravity factors. Capture images with the same camera and keep
the original images and World Observer responses.

The held Skyrim SE comparison on 2026-11-29 closed and restored all three
selected runs (`20261129-143727-d19850`, `20261129-144209-f0d5fb`,
`20261129-144418-35f914`). The exact Morphbench XML export matched the input.
The 90th-percentile downward contribution replayed on the P1-weighted `head`
surface was 0.503 game units at morph 0 and 0.674 at morph 1. This combines
engine bone observations with the matching offline morphed geometry and skin
weights. After reenabling the actor's AI, the asynchronous observer returned
to the animation's rest-relative joint values in both cases. This record
qualifies the held-profile comparison. Rendered motion during ordinary
gameplay remains open.

## 0.12 publication comparisons

Use the existing wall marks, one neutral fill and fresh TEST SE profiles.
Pin the reviewed Elegant mapping and original DDS, the current native DLL and
matrix, and the female TRI with the corrected fur attachment.

- `PublicitySilhouetteSeries(session, appearance).run('coat')` uses the
  `body_pairs()` roster. It reuses one pair per family, high-poly HIMBO and 3BA, and
  records front and profile of slim, muscular and heavy builds. All wolves
  use Timber. Both twins receive the same sliders, including zeroes to clear
  the previous build. The runner checks the actual wolf coefficients and
  requires different arm, thigh, shoulder and abdomen responses.
- `PublicityCoatControls(session, appearance).run('coat')` uses the
  `colour_pairs()` roster. Idgrod, Olda, Seren and Anwen share black hair.
  Olda, Ysolda and Argi share the same skin colour. This run checks live
  RGB and all 12 bound original texture paths for each wolf. Regional
  variants are automatic. The fixed input colour holds across each group,
  while distinct actor seeds can select different patterns in the same pool.

Use the authored `HIMBO Body - Vanilla High Poly Nevernude` and `CBBE 3BBB Amazing
NeverNude` BodySlide projects with Build Morphs and the zeroed presets. Admit the
winning body NIF/TRI for both weights and the expected underwear materials on
the live human. If using TNG, apply the test profile's local stock-race exclusion
to prevent extra body attachments on photographed actors. Use a separate
disposable session for each series. Admit the roster's exact bases and races
and the WerewolfBeast race. Keep screenshots and their readbacks outside Git.

## Execution

Use a disposable TEST SE Autotest session with the exact CLAW 0.11.0 release
payload (HIMBO/CBBE, physics None), original Elegant 4K Randomized, NeverNude
human builds with TRI data, the inspection lighting, RaceMenu and an admitted
DevBench/World Observer setup. Disable independent model, body and texture
writers such as OBody or the Elegant Model Swapper plugin for this scene.
Configure the owned QASmoke bootstrap and admit only the five NPC bases in
the scene data plus the Nord and WerewolfBeast races. The callback needs the
existing guarded `morph_race` binding to `Actor.SetRace`.

Invoke `PublicityScene(session, appearance).run(case)` after the QASmoke bootstrap
from the prepared Autotest run. Use `coat` for the seven colour and lighting
frames. Run `himbo-baseline`, `himbo-expressive`, `cbbe-baseline` and
`cbbe-expressive` in separate disposable sessions with the same asset and room
inputs. A temporary actor created after a same-base twin transforms can already
inherit the beast race. One transform per morph session keeps state isolated.

`appearance` is the effective release directory containing `CoatMapping.xml`
and `CoatLibrary.xml`. Each case records its 1920×1080 frames and a
`CAPTURE_COMPLETE` report with the material readbacks, input values, morph output,
placement and image hashes.
Inspect the actual frames for composition and technical image defects. Keep
the originals, installed dependency paths, saves and runner logs outside Git.
