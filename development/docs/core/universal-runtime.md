# Native compatibility in CLAW 0.15.0

Install the SKSE build and Address Library for the executable you actually
run. Use the VR editions of both in Skyrim VR. RaceMenu/SKEE, skeletons
and optional physics providers must also support that game. A successful
plugin query is only an admission check.

| CMake selector | CLAWPlugin_Edition | Intended host |
| --- | --- | --- |
| SE | 1 | Flat Skyrim SE, including AE layouts |
| VR | 2 | Skyrim VR |
| UNIVERSAL | 3 | Either family for development |

Every build emits `CLAWDistribution.dll`. Install only one. The separate
`CLAWStockFsmpMatrixReader.dll` is SE-only. The VR Body and optional VR
Contacts overlays each carry a VR build. Use the matching meshes and
install the contacts overlay last.

## Loader contract

[RuntimeSupport.h](../../claw/src/cpp/include/claw/RuntimeSupport.h)
shares the SKSE entry checks between the main DLL and the reader.
Both export `SKSEPlugin_Version`, `SKSEPlugin_Query` and `SKSEPlugin_Load`.
The [multi-target SDK](../../claw/src/cpp/dependencies.json) supplies
relocations, virtual dispatch and pre/post-629 structure accessors.
`PluginVersionData{}` with `UsesAddressLibrary()` and `UsesNoStructs()`
sets the SDK's Address Library V5 and layout-independent flags.
The resulting fields are `versionIndependenceEx=3` and
`versionIndependence=1`. All 16 `compatibleVersions` slots and
`xseMinimum` stay zero. The packer reads the separate edition export
directly from the PE and rejects the wrong build even when filenames,
plugin versions and mesh hashes match.

VR Body and VR Contacts share the VR edition tag. The base package
rejects the contact adapter. The optional package requires the exact
generated receiver layout and the CBPC attach and detach calls in its DLL.

Query rejects Creation Kit, missing arguments and incompatible editions.
CommonLib identifies VR by the runtime minor family. The SKSE low nibble
describes the subtype. SKSEVR's `0x010400F1` and canonical `0x010400F0`
both identify VR. [SKSE64](https://github.com/ianpatt/skse64/blob/master/skse64_common/skse_version.h)
also uses subtype 1 for GOG and 2 for Epic. Checking the nibble alone would
route GOG to VR. Earlier SKSEVR builds 1.3.59 and 1.3.64 use subtype 1 too.
The SDK would select flat relocations for that family, so Query refuses
those pre-VR-family encodings in all builds.

Load independently repeats the checks, verifies the host
callbacks used by CommonLib and confirms the executable family with
`REL::Module`. The main plugin requires task, serialization, Papyrus and
messaging interfaces. The reader requires task and messaging. Registration
must succeed. Neither plugin sets a minimum SKSE number for a game patch.

## External interfaces

The SKEE adapter passes the actual `TESObjectREFR` base pointer and uses the
v4 BodyMorph prefix, including when the provider appends the v5 callback.
Runtime resolution still requires the appropriate provider.

CommonLib cannot describe third-party memory layouts. The
[FSMP reader](../../claw/src/cpp/stock-fsmp/README.md) verifies the provider
image, API, Bullet, vtable and live node ownership before using FSMP offsets.
Its routes require known XML and NIF hashes. The VR contact adapter retains
its provider, skeleton and layout checks. A compatible SKSE entry point
alone cannot enable these features.

## Checks

The [combined RC3 tests](../tests/release-0.15.0-rc3.md) cover both installers,
CBPC event delivery and upgrading human saves from 0.14.0. The separate
loader runs below established the entry point contract.

From the checkout, build each selector into its own directory with
`CLAW_BUILD_PLUGIN=ON` and `CLAW_BUILD_TESTS=ON`. For a build made from
`development/tools/build`, run the following with absolute build paths.

```powershell
ctest --test-dir $build -C Release --output-on-failure
& "$build/development/claw/src/cpp/Release/claw-runtime-tests.exe" $readerDll --reader
python -B development/claw/test/cpp/UniversalMetadata.py "$universalBuild/development/claw/src/cpp/Release/CLAWDistribution.dll"
```

The runtime test loads the compiled DLL, checks its data exports, calls
Query with synthetic SKSE hosts and checks early Load refusals. Cases
include 1.6.353 and 1.6.1130 on opposite sides of the layout transition,
the actual VR subtype, older unsupported VR encodings, other patch numbers
and different SKSE numbers. A mock CommonLib module tests relocation ID
selection, the field layout before and from 1.6.629, VR field selection,
host/module mismatches and absence of each required host callback.
These tests use sentinel fields and execute no game functions.
The optional reader command tests the separate build. The independent
universal PE inspection uses `pefile` and rejects unconditional OpenVR
or SKEE imports.

Only a managed in-game run on a specific DLL and executable tests actual
relocations, structure access, transformation and provider behavior there.
[Previous verification](verification-20261031.md) and the published 0.14.0
requirements remain specific to their original binaries.

## Local loader checks on 2026-12-29

These results cover the compatibility change on the 0.15.0 sources with
Skyrim Autotest 0.5.1. The archives were temporary. The existing release
candidate was left intact. Each row used a fresh game process through
Launch Queue, a private profile, a male Nord and the Vanilla weight family.
The VFS column counts verified file selections and required absences.

| Session | Game and SKSE | CLAW DLL SHA-256 prefix | VFS | Scenario |
| --- | --- | --- | ---: | --- |
| 20261229-152832-5b850a | SE 1.7.104 / 2.3.1 | `f1c69ec3d78d` | 45 | 19 steps, FSMP reader, save and reload |
| 20261229-153141-833dcd | VR 1.4.15 / 2.0.12 | `a39c3db7e5a8` | 55 | 11 steps, VR Body without CBPC |
| 20261229-153345-76325f | VR 1.4.15 / 2.0.12 | `63429b8ee4a6` | 66 | 33 steps, optional CBPC layer, Beast Form and natural return |
| 20261229-154112-eff730 | VR 1.4.15 / 2.0.12 | `63429b8ee4a6` | 67 | 44 steps, same files plus the test-only Papyrus reader |

The SE reader (`39566e99e035`) identified stock FSMP 4.1.1 No AVX,
registered PostStep and selected the expected XML and model routes.
Starting QASmoke directly from the menu did not deliver a new-game
notification. A first attempt to configure the actor in that state
was refused. Loading the disposable bootstrap save activated the world.
That first save had an empty session identity and produced
`invalid session record`. A second save made after binding loaded without
that diagnostic and preserved status 5, family and weight 1.0.
This checks the loader and save path. It does not repeat the gravity
measurements. The minimal profiles contained no optional preset catalogue.

VR used a virtual Vive. The body morph interface was available.
The separate SKEE Override interface was unavailable. Both Beast Form
runs validated 22 player shapes and released all 22 aliases on return.
The first recorded two revoked operations with no live owner. In the
instrumented run CBPC initially declined 24 calls, then CLAW logged
recovery after 382 ms. Three reads of slot 0 returned status 4 and 95/95
accepted regions in generation 6. After return, status 10 indicated
retained indices with no live wolf receivers. Touch events and visibility
in a physical headset require separate checks. See the
[contact check](../../claw%20vr/test/components/vr-body/player_run.py)
and [test reader](../../claw%20vr/test/components/contacts/CLAWContactReadback.psc).

All four processes closed normally with exit code 0. The runner verified
unchanged original saves, restoration without errors and closed requests.
SE 1.5.97, 1.6.353, 1.6.1130, GOG and Epic were exercised with synthetic
loader inputs only. The universal build was tested offline.
