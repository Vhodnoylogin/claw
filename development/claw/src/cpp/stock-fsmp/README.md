# CLAW stock FSMP anatomy reader

For 0.15.0 the reader shares the [SE loader checks](../../../../docs/core/universal-runtime.md)
with the main DLL. Use SKSE and Address Library for the installed game.
The offsets in `FsmpOwnership.h` refer to the verified FSMP images.
Changing the Skyrim patch does not authorize a different solver layout.

The companion uses the public FSMP PostStep callback with the exact Windows images listed in `FSMP-4.1.1-ABI.json` (stable) and `FSMP-4.2.0-beta.2-ABI.json` (public preview). It verifies each solver body's current Skyrim node and skeleton identity before carrying the solution to the playable werewolf's skinned model. The [0.14.0 SE package](../../../../docs/tests/se-gravity.md) offers breast and abdomen gravity separately. Older tail routes remain in the reader for historical configurations. The stock provider remains a separate download.

Build in the x64 Visual Studio 18 native tools environment with Python 3.12 and the SDK inputs pinned in `BUILD-RECIPE.json`, `BULLET-HEADERS.json` and `UPSTREAM.json`. Run `python build.py --recipe BUILD-RECIPE.json --bullet-closure BULLET-HEADERS.json --msvc-bin PATH --commonlib-tree PATH --commonlib-lib FILE --dependency-prefix PATH --bullet-headers PATH --out NEW_FOLDER` with the pinned inputs. The build leaves the input tree intact and writes logs, the DLL and its digest to the new output folder. `RoutePins.inc` describes the tested companion data routes in the CLAW archive.

The `upstream` directory retains the public FSMP API header and its project notices, and the Bullet license.

The reader and the main native project share the [write-admission function](../src/StockFsmpWriteAdmission.cpp). The [owned test fixture](../../../../docs/tests/physics-probe-fixture.md) exercises two separately registered wolf bodies in one disposable SE session.


## Binding lifetime

Since reader 0.0.3 the SE installer keeps the ordinary bodies and the
player aliases static. On the main thread after both DataLoaded and
provider initialization, the reader checks the known model path and both
weight endpoints for each selected sex on ARMA 000CDD87. It selects the
private third-person model in `Actors/WerewolfBeast/CLAW/Gravity` in
memory only. The form is shared by actors that use this armature. Solver
transfer remains restricted to the player. A missing provider, unrecognized
route or third-party replacement leaves the ordinary path untouched.
This prevents Skyrim from attaching the mesh-owned abdomen bones to the
actor root in the absence of the FSMP skeleton merge.

The adapter uses only the common PostStep interface. It requires the API minor
version assigned to the recognized image and checks the Bullet version.
It copies solver outputs during the callback. The main task rechecks the
current actor, mesh, skeleton, skin slots, anchors, scales, sex and generation
before committing an update. A long previous game frame can delay observation
of a binding. It must never authorize reuse of an old solver pose. The maximum
age of a solution remains 80 ms. The cleanup heartbeat still expires after
220 ms without a write.

Only exact anatomy XML and mesh combinations in RoutePins.inc qualify.
A Morphbench export is an authoring input. It still needs review, an explicit
digest for the selected NIF pair, a companion rebuild, and a fresh in-game
measurement. A hash mismatch disables the transfer, even for equivalent XML.
The tail-only path does not require this transfer.

Reader 0.0.5 adds four approved 0.16.0 profiles. The package builder reads
the reader's Release directory and BUILD.json under binaries/Reader, checks
the exported version and finds each settledXml digest in the DLL. Profile
selection, provider requirements and the base mesh fallback are unchanged.
