# CLAW paired editor for Morphbench

Open the plugin in Morphbench and select the body family, the human model
and the matching werewolf. Use a matching NIF and TRI for each. Choose
**Open pair**, then change a human slider. The human preview uses the
slider directly. The wolf preview uses CLAW's C++ projection compiled to
WebAssembly. Changing a matrix gain updates the wolf while retaining the
human inputs. Export the edited matrix and import it again to restore the
coefficients. See the [matrix contract](docs/sparse-matrices.md).

Version 0.4.0-dev.14 uses one ordered revision for both models on hosts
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
The source and tests originated in the [dev.13 plugin](https://github.com/Vhodnoylogin/claw-morphbench-plugin)
at revision `447074bd25ae4952389157943a5f0496eb8bad77`. Current development
is here. Keep the game packages and the add-on package separate.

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
