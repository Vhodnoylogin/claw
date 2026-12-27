# CLAW paired editor for Morphbench

Open the plugin in Morphbench and select the body family, the human model
and the matching werewolf. Use a matching NIF and TRI for each. Choose
**Open comparison pair**, then change a human slider. The human preview uses the
slider directly. The wolf preview uses CLAW's C++ projection compiled to
WebAssembly. Changing a matrix gain updates the wolf while retaining the
human inputs. Export the edited matrix and import it again to restore the
coefficients. See the [matrix contract](docs/sparse-matrices.md).

Version 0.4.0-dev.17 uses one ordered revision for both models on hosts
advertising `previews.morphs.batch`. The host validates and stages both
models before updating the canvases. A refused edit leaves the previous
pair available. Earlier hosts apply one scoped request per preview. The
editor waits for both before acknowledging an edit on those hosts.

## Build

From the repository root with Python 3.12, Node.js and Clang with wasm-ld
available, run the following commands. Use `--wasm-compiler <path>` if
Clang is outside the search path.

```sh
python -B development/tools/build/build.py morphbench-plugin
python -B development/tools/build/build.py test-morphbench
node --require ./development/morphbench-plugin/target/plugin/matrix-kernel.js development/morphbench-plugin/test/sdk-integration.cjs development/morphbench-plugin/target/plugin/catalog.json <morphbench>/development/src/main/application/web/addon-sdk.js
```

Install only `development/morphbench-plugin/target/plugin/claw-human-link-dev-001.zip` in Morphbench.
The [lock](src/dependencies.json) pins the two [kernel interfaces](../common%20part/README.md)
and the original seven-profile exchange SHA. The editor reads the indexed
rules in memory. It compiles both C++ implementations to WASM, checks for
changes during compilation and records their actual digests.
Maintain the comparison plugin, its tests and SDK integration in this
module. Build the editor separately from the Skyrim installer. The
[earlier plugin source](https://github.com/Vhodnoylogin/claw/tree/9584c8a8c807e364aa58808e988130c0e76bf64e)
and [0.3.0 page materials](https://github.com/Vhodnoylogin/claw/tree/42c99ee2895d792463d1e296689e8f079786248e/src/main/resources)
remain in the history of this repository. The dev.13 import was based on
`447074bd25ae4952389157943a5f0496eb8bad77`.

## Repeat the two-pair browser scene

Use a fresh output directory, Morphbench's Python runtime, a frozen host
source tree, its matching launcher vendor directory and a native
`claw-preset-tool` with the matrix command. Node needs Playwright and
Chromium. `CLAW_PLAYWRIGHT` and `CLAW_CHROMIUM` can select local installations.
Under the human input root provide `HIMBO-5.8/male/malebody_1.nif` and
`3BA-2.48/female/femalebody_1.nif` with adjacent `malebody.tri` and
`femalebody.tri`. The wolf input is the
[verified core split](../docs/core/core-chest-split.md) folder `vr-input`.

```sh
python -B development/morphbench-plugin/test/run_pair.py --host <morphbench>/development/src/main/application --vendor <launcher>/vendor --build development/morphbench-plugin/target/plugin --human <human-root> --wolf <vr-input> --native <claw-preset-tool> --out <new-directory> --expect batch
```

Use `--expect legacy` for hosts without the batch capability. The test
records the actual SDK writes. The scene starts a disposable loopback host with a 32 MiB export allowance
for full vertex captures. It checks HIMBO PecsSize and 3BA ChestWidth,
edits rib-cage gain, verifies another edit changed the mesh, and reopens the
export. It compares geometry hashes and checks browser, WASM and native
float32 output for eight states. Raw assets and receipts stay local.
The scene covers fixed geometry in the browser. In-game skinning, CBPC
contacts and visibility require their own measurements.

## SE gravity preflight

Generate a [reference for the installed FOMOD selection](../docs/tests/se-gravity.md)
with MorphBench 0.11.0-rc.2. Expand **Diagnostics and vertex inspection**
and **All current vertices and displacement from initial model**.
In **CLAW gravity preflight**, select that
reference, then **Read all vertices in both previews**. The report checks
NIF identity and the expected pre-skin positions on four surfaces. It
distinguishes joint projections that depend on attachment to a skeleton.
The web SDK reads vertices. The reference comes from MorphBench's Python
API. Neither runs the game's solver.

Use the ordinary human JSON importer with the file exported by
`gravity_readback.py --preview-out` to reproduce the controlled input key,
normalized actor weight and available face and height values. The file
does not capture unrelated morph providers. Select the matching fixed
human and wolf models before comparing results.

To check the preview by hand, select the full report from
`gravity_readback.py --out` in **Optional game report** after importing
the corresponding human inputs. Read both previews. The editor checks
the selected files, provider route, effective channels, indices and
sampled CPU positions. The snapshot includes the run ID and maximum error.
Clear the game report before experimenting with different inputs.

For an automated comparison, set `--wolf` to the installed wolf
`Meshes/Actors/WerewolfBeast/Character Assets` directory and add
`--gravity male-reference.json female-reference.json` to the browser
command above. Add `--observed male-report.json female-report.json` for
the complete readback reports from the game. This exercises the JSON
importer and adds two measured states to the native and WASM checks.
Keep `--wolf` pointed at Character Assets for every switch combination.
The test resolves each active private NIF from the adjacent `CLAW/Gravity`
directory according to the reference and keeps the TRI in Character Assets.
The status line shows the reference options and identifies the static
fallback without FSMP. These labels describe the supplied reference. The
paired test checks the game report against the same XML, models, skeleton
and provider route before importing the actor.
It requires the same NIF and TRI hashes and compares every measured
channel and selected vertex before skinning with the browser result.
