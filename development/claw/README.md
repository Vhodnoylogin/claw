# CLAW — Customizable Lycanthrope Appearance and Weight

Human body morphs shape male and female werewolves through editable coefficient
and function matrices. CLAW supports HIMBO, CBBE, CBBE+3BA, BHUNP, classic UNP Renewal and
separate male/female Vanilla matrices. Available human face and stature inputs
also influence the head, ears, tail and claws. Users can install ten optional coats from the original Elegant Randomized
component. CLAW uses the installed base coat when the selected textures are unavailable. Optional OBody integration supplies human preset inputs to
eligible actors first encountered as werewolves. Skin tone selects the base
coat and hair colour influences the head and fur.

[CLAW 0.14.0](../docs/tests/release-0.14.0-2026-12-27.md) targets Skyrim SE.
Its FOMOD independently enables abdomen sag for either player body and
breast sag for the female player body. Both default to off. These two
options require Skyrim SE 1.7.104 and stock Faster HDT-SMP 4.1.1.
Replace the previous installation completely when changing options.
Tail motion, CBPC and VR are outside this package.

The **0.15.0 SE preview** reduces breast and belly bounce after a sudden
movement while keeping the same resting sag settings. You can still
choose either effect, both or neither in the installer.
Use SKSE and Address Library for your installed game. The new DLL checks
the edition and available interfaces. The optional effects still need a
supported Faster HDT-SMP build. See [compatibility](../docs/core/universal-runtime.md).
[See the motion checks](../docs/tests/se-gravity.md#0150-vertical-damping).

Every matrix explicitly reads `$actor.weight`, independently of the already
effective RaceMenu morph values. The installer selects one male and one female
family. Native and the matching development Morphbench plugin use the same
compiled evaluator. See the [SE gravity procedure](../docs/tests/se-gravity.md)
and the [historical 0.10.0 verification record](../docs/tests/release-0.10.0-2026-11-13.md).

[Released downloads](https://github.com/Vhodnoylogin/claw/releases)
· [Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/194798)
· [Русский](README.ru.md)

## Source layout

```text
src/                   # SKSE, Papyrus, authoring, editor
../docs/core/          # Build and technical documentation
test/                  # Native tests, Python checks and inspection fixtures
resources/             # Donors, recipes, records, matrices and media
target/                # Ignored generated files, dependencies, reports and archives
```

Only source and authored input resources are tracked. Original binary donor
meshes are source inputs with recorded provenance; generated NIF/TRI, ESP, PEX,
DLL and ZIP files belong in `target/` and GitHub Release assets. Older release
commits and tags retain their historical layout; history has not been rewritten.

CLAW owns the [shared libraries](../common%20part/README.md) used by CLAW,
Living Physique and their Morphbench tools. Consumers pin and compile these
sources from this repository.

The planned optional [VR body](../claw%20vr/src/components/vr-body/README.md) and
[adult anatomy supplement](src/components/adult-anatomy/README.md) remain
separate component directories within this repository. Their implementation
order is recorded in the roadmap; these directories do not imply completed
features or additional runtime downloads.

The optional [CLAW Morphbench comparison plugin](../morphbench-plugin/README.md)
previews a human and werewolf together, edits coefficients and exports matrices.
The game mod and the separately packaged plugin compile the same evaluator.
Keep the [matrix indices](../docs/core/matrix-contract.md#indexed-matrices-at-startup) and their `matrices/` directory together.

## Build and checks

Run the following commands from the repository root.

```text
python development/tools/build/build.py test
python development/tools/build/build.py test-integration
python development/tools/build/build.py bodies --help
python development/tools/build/build.py native -?
python development/tools/build/build.py plugins --help
python development/tools/build/build.py package --help
```

The workspace CMake project also supports ordinary `cmake -S development/tools/build -B target/native`
configuration. Native builds use an external pinned CommonLibSSE-NG SDK and the
official SKEE/OBody headers. Local tool paths go in ignored `build.local.json`.
Read the [build instructions](../docs/core/rebuild.md) for exact prerequisites,
body authoring stages, packaging and the distinction between source checks and
game acceptance. Building never implicitly installs a mod or starts Skyrim.

`test` runs source-level tests. `test-integration` additionally requires built
body/test-plugin resources and explicitly prepared historical package references;
see [test prerequisites](test/README.md). Missing integration inputs are not
reported as successful coverage.

## Installation and scope

The working mod is one FOMOD archive. The installer has separate male and
female pages: HIMBO or Vanilla for males; CBBE, CBBE+3BA, BHUNP 3.34 Advanced Ver4,
classic UNP Renewal 4.6 or Vanilla for females. Choices stay available; active plugin markers only suggest
a default. When multiple body mods are installed, choose the actual winning body
resources and build morphs for that body. The BHUNP choice requires BHUNP 3.34
Advanced Ver4, Build Morphs output and a compatible UNP skin, with that body's own
dependencies installed separately. Replacement bodies are required only for their
selected matrices; Vanilla and classic UNP body deformation use weight; no nonexistent UNP BodySlide sliders are invented.
Standalone NPC/follower bodies are unsupported by default. They require an
explicit, tested compatibility setup; CLAW does not universally identify their
body family. See [per-actor body families](../docs/core/mixed-body-families.md).
Keep Elegant Werewolf Replacer as the credited base dependency. Install a compatible XP32 skeleton,
runtime-matched SKSE, RaceMenu/SKEE, Address Library and Microsoft Visual C++ x64
runtime. OBody and its own requirements apply when automatic preset distribution
or the optional originally-beast source host is used. Dependencies remain separate
mods. Install Elegant through your mod manager and let CLAW's meshes win. If upgrading
from the withdrawn 0.9.0, replace its installed copy completely. Keep the separate
Elegant installation enabled. Existing saved actors
keep their stored conversion matrices after an update; a new game adopts the new
defaults. Reinstalling a family choice alone does not reset existing actors.

One CommonLib DLL targets SE, AE and VR. The current 0.9.0 acceptance includes
199 game checks covering all ten actual coat bindings, missing/damaged optional
textures, engine transparency, save/load and joint Living Physique source
preservation with exact native/Morphbench results. See the
[dated verification](../docs/tests/release-0.9.0-2026-11-11.md) for the tested
runtime and scope. The earlier 0.8 technical game checks on Skyrim
SE 1.7.104 / SKSE 2.3.1 cover both Vanilla sexes through transformation, model
refresh, save/load and human return. The separate BHUNP/HIMBO run also passed
all mechanical phases and its real 47-key BHUNP source proof, then ended
abnormally during teardown; its overall result remains failed. The verification
record preserves this limit and earlier HIMBO/3BA and born-werewolf evidence.
CBBE and other runtime boundaries have offline coverage; SE checks do not
establish AE or VR game acceptance.

In 0.9.0 the named matrix output passes through a map of intervals to
external materials. The archive contains the mapping and catalog. Every
texture comes from the author's separately installed Elegant download.
See the [installation guide](resources/publication/runtime/README.md)
for the optional ten-coat MO2 setup and validation/fallback behaviour. Missing or
incomplete optional coats retain the separately installed Elegant base material.
Minimal provisional links also cover the previously unused Living Physique outputs;
their artistic calibration remains deferred. Classic UNP Renewal, the opacity ownership fix and human reference-scale
capture remain part of this build.

The [5 November record](../docs/core/verification-20261105.md) establishes a
complete original-UNP lifecycle. The [6 November record](../docs/core/verification-20261106.md)
records mixed-origin coat persistence, material restoration and stature checks.
The [withdrawn 0.9.0 verification](../docs/core/verification-20261108.md) identifies
the final archive and its exact validation scope. Different runtime builds,
complete-palette rendering and artistic quality are distinct checks.

Optional motion physics is included in 0.10.0. Further breast geometry work,
the VR body, contacts and final visual review remain separate roadmap items. See the [roadmap](../docs/core/roadmap.md),
[release notes](resources/publication/CLAW-0.10.0.md),
[matrix contract](../docs/core/matrix-contract.md),
[coat contract](../docs/core/coat-library.md) and
[reusable inspection configuration](test/resources/inspection/README.md).

## Repository and releases

Released source belongs on `main`. One development branch starts from the latest
released main; unfinished work stays there. All tests share `test/` and are
excluded from the working installer. Follow the
[release workflow](../docs/core/release-workflow.md).

The original bodies derive from Elegant Werewolf Replacer. Credit
[Wolflady500](https://www.nexusmods.com/profile/Wolflady500) and
[KaienHash](https://www.nexusmods.com/profile/KaienHash); see the
[donor record](resources/donors/README.md) for permissions and limits.
Developed with assistance from [Codex](https://github.com/codex).
