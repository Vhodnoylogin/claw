# Building CLAW from source

The current source layout separates maintained inputs from generated output.
Production sources live in `src/`, every test and reusable fixture in
`test/`, and generated files in ignored `target/` or an explicit external
build directory. Run direct `src/` commands inside `development/claw/`. Run `python development/tools/build/build.py` and top-level CMake commands at the repository root.

The released 0.7.0.0 runtime has its own [recorded game evidence](verification-20261031.md).
The reorganized donor pipeline has now passed a fresh Steam Blender 5.2.3 LTS
build from all three original donors: six exact legacy files, six strict repaired
files and six expressive destinations matching the 0.7.0.0 installer bytewise.
The historical archive was comparison evidence, never an input to generation.
This is body-resource reproduction, not a new installation or game result.

## Inputs and tools

- Python 3.12 and the dependencies required by the selected stage, including NumPy.
- Blender and PyNifly for the donor pipeline. Keep Blender's interface in English:
  PyNifly's material-node lookup expects `Material Output`.
- The pinned original Elegant male/female meshes and XP32 skeleton in
  [donors](../../claw/resources/donors/README.md), with their original permissions and hashes.
- CommonLib and the dependency versions recorded in
  [the native build inputs](../../claw/src/cpp/dependencies.json), plus the required C++ tools.
- Spriggit for compiling maintained YAML; the Papyrus compiler and declared
  imports for scripts. Compiled products are not stored in Git.

Configure machine paths in ignored `build.local.json` at the repository root:

```json
{
  "mods": "D:/MO2/Skyrim SE/mods",
  "blender": "C:/Program Files (x86)/Steam/steamapps/common/Blender/blender.exe",
  "pynifly": "C:/Blender/addons/io_scene_nifly",
  "sevenZip": "C:/Program Files/7-Zip/7z.exe",
  "morphbench": "../morphbench/development/src/main/application/mb.py"
}
```

Use actual installed paths and verify producer versions. The historical donor
export used Blender 5.2.2 LTS; differences must be diagnosed rather than accepted
by disabling the pinned input checks.
The legacy path adapter still requires a configured `mods` key for external tool
locations. The body pipeline does not substitute installed meshes for the donors.

## Fresh bodies

```powershell
python src/python/build-tools/fresh-body-pipeline.py --out target/bodies/review-1
```

Choose a new directory. This reads original donors and
`resources/recipes/build.json`, records source/tool hashes and builds
legacy stages before applying `surface-repair-v1.json`. It does not read installed
MO2 bodies as substitutes or use a historical release as a build input. An optional
historical reference under `target/references/` is comparison evidence only.
A missing reference is not permission to skip before-repair hashes. Read
`fresh-body-report.json` in the output directory and retain mismatch diagnoses.
The expressive fields are described in [expressive-body.md](expressive-body.md).

The older `build-surface-repair.py` consumes a supplied baseline body directory.
Replaying repair against a downloaded baseline is a different check from rebuilding
that baseline from original donors.

The completed source-build report is `fresh-body-report.json`, status
`fresh-source-through-070-built`; it records the producer and every input/output
hash. The female legacy slimming path preserves the original local-space float32
vertex additions. Routing that path through the world-space helper introduced an
extra inverse-matrix multiplication and changed packed output. The correction is
in CLAW's own `build-female.py`; no third-party exporter was patched.

## Native code, plugins and scripts

Native source and CommonLib builds are in [src/cpp](../../claw/src/cpp/README.md):

```powershell
pwsh -File src/cpp/build.ps1 `
  -BuildDir target/native/review-1 `
  -CommonLibDir '<pinned-CommonLib-source>' `
  -SkeeHeader '<official-SKEE>/IPluginInterface.h' -BuildTests
```

The [common library](../../common%20part/README.md) separates public headers
from `Projection.inl` and the CLAW adapter `MatrixKernel.cpp` (including
`SourceBinding.inl`). The optional
[Morphbench module](../../morphbench-plugin/README.md) builds its own WebAssembly
artifact with those same sources.

Runtime plugin source is text in `resources/plugins/`; test plugin source
is in `test/resources/plugins/`. Compile the YAML through Spriggit:

```powershell
python src/python/build-tools/plugin.py build
python src/python/build-tools/plugin.py check
```

Generated ESP files go under `target/plugins/` and `target/test-assets/`.
The legacy full `build-all.py` package stage expects the separately generated
`target/plugins/released/CLAW.esp`; compile its YAML first rather than restoring
an old compiled plugin from Git or a historical archive.
`check` compares reconstructed records; plugin-header serialization and source
record equality are separate checks. Papyrus source is in `src/papyrus/claw/`
and `src/papyrus/obody/`; integration examples have their own source directory.
Read each compiler entrypoint's options before supplying game imports. PEX, ESP
and DLL outputs never become source through LFS.

## Checks and packaging

The root build entrypoint exposes `test`, `test-integration`, `bodies`, `native`,
`plugins`, `package` and `package-core` actions. `python development/tools/build/build.py test` runs the source-level unit,
physics and VR Python suites; it does not run the compiled inspection validator.
Native CTest checks are part of the native build contract. All test code and
fixtures are under [test](../../claw/test/README.md).

`python development/tools/build/build.py test-integration` runs the prepared-resource tests and inspection
validator. Compile the wild fixture from
`test/resources/plugins/` before its record tests and inspection validator.
Real-body regression cases also require their declared generated inputs, while
the older unified-installer regression deliberately checks an exact historical
manifest and components. These are explicit integration/reference preconditions;
copying a warm `target/` into a snapshot does not prove a clean-source test pass.
Keep missing-input failures and optional-integration skips visible.

Packaging requires completed body/native/plugin/script stages, exact source and
dependency identities, actual FOMOD selection checks and a minimality audit. Keep
the working archive and optional `test_` archive under `target/` or a declared
external release directory. Follow [release-workflow.md](release-workflow.md).
The working package reads both [indices and their referenced parts](matrix-contract.md#indexed-matrices-at-startup)
from `resources/config/`, plus CoatMapping.xml and CoatLibrary.xml from `resources/appearance/`.
It rejects DDS files and unreferenced runtime payloads. Elegant is installed
separately by the player. Reuse of previously compiled body, ESP or PEX outputs
must be recorded with their source lineage and hashes.

## CLAW 0.14 core FOMOD

Use `package-core` to assemble the existing 0.13.0 installer layout with the
0.14 core chest split and current native outputs. Generate the split receipt with
the [core chest split](core-chest-split.md) builder and keep the 0.13.0 archive,
split resources, compilation outputs and release receipts in the external build
directory.

### Build 0.14.0 SE

The FOMOD recipe requires an external 0.13.0 template archive with SHA-256
`ef290461db221792e0bb7a31de8d91b9feda4de146bafb4f86ef9f38a480a03e`.
The template is a retained build input, outside Git and the public release.
A clean checkout can build native code independently with its dependencies.
Full installer reproduction also requires the retained template and the
matching split inventory.

Use a fresh external CMake build tree with `-DCLAW_RUNTIME=SE`,
`-DCLAW_BUILD_PLUGIN=ON` and the [native SDK inputs](../../claw/src/cpp/README.md).
Build the Release configuration with MSBuild and run CTest. Retain
`CMakeCache.txt`, the object files and the build logs. The packaging tool
checks compilation units, dependencies, compiler flags and linker inputs.
Build the [stock reader](../../claw/src/cpp/stock-fsmp/README.md) separately.
Keep the template, split inventory, assets and 7-Zip inputs described below.

```powershell
python -B development/tools/build/build.py prepare-core --version 0.14.0 `
  --template "$template" --seven-zip "$sevenZip" --split-receipt "$split/core-chest-split.json" `
  --se-build "$seBuild" --reader "$reader/Release/CLAWStockFsmpMatrixReader.dll" `
  --reader-receipt "$reader/BUILD.json" --out "$out/INPUTS.json"
if ($LASTEXITCODE) { throw "SE build inputs failed verification" }
python -B development/tools/build/build.py package-core --inputs "$out/INPUTS.json" --out "$out/CLAW-0.14.0-SE.7z"
```

Keep the archive and adjacent JSON together for the [VR preview](../../claw%20vr/README.md).
Use the [SE gravity procedure](../tests/se-gravity.md) for the actual
installer selections. Its game observations are separate from the build receipt.

### Rebuild the historical 0.14.0 development preview

Use Python 3.12 and a fresh output folder outside the checkout. Set the variables
below to absolute paths. `$split` contains the original verified
`core-chest-split.json` and adjacent `assets/` tree. `$native` contains separate
`core` and `reader` build directories. `$template` is the 0.13.0 SE installer
file and `$sevenZip` is the reviewed 7-Zip executable.

```powershell
python development/tools/build/build.py prepare-core `
  --template "$template" --seven-zip "$sevenZip" `
  --split-receipt "$split/core-chest-split.json" `
  --runtime "$native/core/src/cpp/Release/CLAWDistribution.dll" `
  --runtime-receipt "$native/core/BUILD.json" `
  --reader "$native/reader/Release/CLAWStockFsmpMatrixReader.dll" `
  --reader-receipt "$native/reader/BUILD.json" --out "$out/INPUTS.json"
if ($LASTEXITCODE) { throw "Core input verification failed" }
python development/tools/build/build.py package-core --inputs "$out/INPUTS.json" --out "$out/CLAW-0.14.0-dev-SE.7z"
```

New schema 2 input manifests pin the two indices and every referenced XML.
The packaging check compares each installed family and the coat rules with
the original template. Schema 1 receipts remain usable for historical
single-file rebuilds. The [preparation script](../../tools/release-builder/src/prepare-core-014.py) pins the
template, tool, original split receipt from `af02c9e78e81eb16f25b9c055592aead3eb60b49`
and [preview header](../../tools/release-builder/resources/PREVIEW-HEADER.md).
Move the original split inventory intact. A newly generated inventory can have
different paths and requires a separate review. Generate a fresh INPUTS file
after relocating any files. It contains absolute paths and stays outside Git.

Supply the original CMake build inventory with the runtime DLL. It records the
image SHA-256 and size, `sourceSha256` for the CMake inputs, C++ sources and
headers, and `toolAndLibrarySha256` for the external build tools and dependencies.
Preparation compares each recorded source against this checkout, relative to
their original common directory. External tool hashes are checked for presence
and format. The [stock reader builder](../../claw/src/cpp/stock-fsmp/README.md) emits its
own receipt with the recipe and Bullet header inventory hashes.
Both images must match their respective build receipts. This procedure requires
the earlier build records and does not compile binaries or qualify gameplay.

### General package-core input contract

The input JSON has `schemaVersion: 1`, `templateVersion: "0.13.0"`, the new
`version`, and the full Git SHA in `sourceSplitCommit`. Use absolute paths and
SHA-256 hashes as `{ "path": "...", "sha256": "..." }` for each of the following:

| Input field | File |
| --- | --- |
| `template` | Original 0.13.0 SE core installer used by the split builder |
| `sevenZip` | 7-Zip executable |
| `splitReceipt` | `core-chest-split.json` with the five NIFs and two TRIs in its adjacent `assets/` tree |
| `runtime.image` and `runtime.compileReceipt` | `CLAWDistribution.dll` and its native build receipt |
| `stockFsmpReader.image` and `stockFsmpReader.compileReceipt` | Stock FSMP reader DLL and its build receipt |
| `readmePrefix` | Release notes to prepend to the template README |

Each compilation receipt supplies `sha256` and `bytes` for its DLL. The composer
preserves the template ESP, PEX, licenses, and FOMOD choices. Its receipt records
the exact replacements and all eight motion routes. An optional
`--expected <comparison.json>` takes `image` and `manifest` path/hash pairs for
offline comparison with an earlier 0.14 build. The comparison checks the complete
extracted member inventory and all replacement bytes. Gameplay acceptance applies
to the game runs recorded against the built archive.

## Historical build documentation

The original [0.7 source/build record](https://github.com/Vhodnoylogin/claw/blob/53e8f3872533f193483a4ee683d3bece1fe3eafa/release/working-installer/SOURCE.md)
and [earlier donor/build narrative](https://github.com/Vhodnoylogin/claw/blob/53e8f3872533f193483a4ee683d3bece1fe3eafa/docs/rebuild.md)
are pinned to the original tree. Their paths describe those historical commits.
Current layout and fresh-build acceptance follow this document and current reports.
