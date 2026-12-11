# CLAW 0.13.0 stock FSMP anatomy reader

The companion uses the public FSMP PostStep callback with the four exact official FSMP 4.1.1 Windows images in `FSMP-4.1.1-ABI.json`. It verifies each solver body's current Skyrim node and skeleton identity before carrying the solution to the playable werewolf's skinned model. The belly, breast and tail options use their independent installer settings. The stock provider remains a separate download.

Build in the x64 Visual Studio 18 native tools environment with Python 3.12 and the SDK inputs pinned in `BUILD-RECIPE.json`, `BULLET-HEADERS.json` and `UPSTREAM.json`. Run `python build.py --recipe BUILD-RECIPE.json --bullet-closure BULLET-HEADERS.json --msvc-bin PATH --commonlib-tree PATH --commonlib-lib FILE --dependency-prefix PATH --bullet-headers PATH --out NEW_FOLDER` with the pinned inputs. The build leaves the input tree intact and writes logs, the DLL and its digest to the new output folder. `RoutePins.inc` describes the tested companion data routes in the CLAW archive.

The `upstream` directory retains the public FSMP API header and its project notices, and the Bullet license.

The reader and the main native project share the [write-admission function](../src/StockFsmpWriteAdmission.cpp). The [owned test fixture](../../../test/docs/physics-probe-fixture.md) exercises two separately registered wolf bodies in one disposable SE session.
