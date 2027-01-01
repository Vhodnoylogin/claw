# CLAW - Customizable Lycanthrope Appearance and Weight

CLAW uses human body shape, weight and appearance to customize each werewolf.
It supports male and female characters, including NPCs.

**[Skyrim SE 0.16.0](https://github.com/Vhodnoylogin/claw/releases/tag/claw%2F0.16.0)**
В· **[Skyrim VR 0.15.0 pair](https://github.com/Vhodnoylogin/claw/releases/tag/claw%2F0.15.0)**
В· [English](development/claw/README.md) В· [Р СѓСЃСЃРєРёР№](development/claw/README.ru.md)
В· [Modder guide](development/docs/core/modder-guide.md)

The FOMOD offers two independent player effects. Abdomen motion works on
both bodies. Breast motion works on the female body. Both default to off.
The effects require Skyrim SE 1.7.104 and a separate Faster HDT-SMP 4.1.1
installation. Replace the old installation completely when updating or
changing options. In Skyrim VR, leave both SE effects off.

## 0.16.0 for Skyrim SE

The existing optional coats now yield 62 head and body combinations, up from 43.
Breast and abdomen motion settles sooner after turns with the same resting shape.
CLAW.esp uses Form 44 and detects OBody NG automatically. Elegant is still required.

Replace the old installation completely. If your save uses the old OBody
Integration ESP, keep that save with its original profile and start a new
game for 0.16.0. Removing a running quest from a save is untested.
See the [game checks](development/docs/tests/compatibility-0.16.0.md).
VR users should keep both 0.15.0 packages until the separate VR release.

## 0.15.0

See the [headset results](development/docs/tests/release-0.15.0-rc4.md)
and [save upgrade checks](development/docs/tests/release-0.15.0-rc3.md).

Install SKSE and Address Library for your game and use the matching SE or VR
package. The [native compatibility guide](development/docs/core/universal-runtime.md)
explains which builds have been tested and what the physics providers require.

In Skyrim SE, the breasts and abdomen bounce less after a sudden movement.
The [two installer options](development/claw/README.md) stay independent.
The resting shape and travel limits are unchanged.

The [0.15.0 VR add-on](development/claw%20vr/README.md) gives you a
first-person werewolf body and paws. The female body shows the outside
of the torso fur so fewer strands cross the view when looking ahead.

For Skyrim VR, install the 0.15.0 core with both SE motion options off.
Install the matching 0.15.0 VR add-on after it. Replace any older add-on
completely so the VR DLL matches the player mesh. Choose your player body
and either **Standard body** or **CBPC touch detection** in the same
[VR installer](development/claw%20vr/README.md#release-installer).
The second option lets CBPC detect touches on the transformed player and other werewolves.
If CBPC temporarily refuses an area during transformation, CLAW now
retries it without adding the accepted areas twice.
Back up a human-form save first. The
[VR test results](development/claw%20vr/test/resources/inspection/vr-addon/README.md)
cover both eyes, touch events and the return to human form.

## Development workspace

Inside `development/`, each module keeps code in `src/`, checks and fixtures in `test/` and authored inputs in `resources/`.

| Directory | Contents |
| --- | --- |
| [common part](development/common%20part/README.md) | Shared C++ projection and matrix ABI, compiled by the game and editor. |
| [claw](development/claw/README.md) | Main mod, SKSE runtime, Papyrus and authoring tools. |
| [claw vr](development/claw%20vr/README.md) | First-person assets, VR dispatch and inspection scenes. Requires CLAW. |
| [morphbench-plugin](development/morphbench-plugin/README.md) | Optional paired Morphbench editor for visual testing outside Skyrim. |
| [tools/release-builder](development/tools/release-builder/src/) | Core and VR archive builders, provenance checks and package tests. |
| [Architecture graph](architecture/graph/README.md) | Development graph and versioned evidence. |

See [build instructions](development/docs/core/rebuild.md), [engineering notes](development/docs/maintenance.md) and [formal models](architecture/verification/README.md).

Run these commands at the repository root with Python 3.12. Archive inputs and output paths should be absolute.

    python -B development/tools/build/build.py test
    python -B development/tools/build/build.py test-morphbench
    python -B development/tools/build/build.py test-vr
    python -B development/tools/build/build.py test-release
    python -B development/tools/build/build.py prepare-core --help
    python -B development/tools/build/build.py package-core --help
    python -B development/tools/build/build.py vr --help
    python -B development/tools/build/build.py package-vr --help

The core and VR test commands replace the former per-module build scripts. The vr action prepares resources and package-vr creates the candidate archive.
For offline native tests use a fresh build directory.

    cmake -S development/tools/build -B target/native -DCLAW_BUILD_TESTS=ON -DCLAW_BUILD_PLUGIN=OFF
    cmake --build target/native --config Release
    ctest --test-dir target/native -C Release --output-on-failure

For the branch policy see [release workflow](development/docs/core/release-workflow.md).
Find the project on [GitHub Releases](https://github.com/Vhodnoylogin/claw/releases)
and [Nexus Mods](https://www.nexusmods.com/skyrimspecialedition/mods/194798).

## License

Copyright (c) 2026 CLAW contributors. The distributed SKSE plugins built
with CommonLibSSE-NG are free software. You can redistribute and modify
them under the [GNU General Public License](https://www.gnu.org/licenses/gpl-3.0.html)
as published by the Free Software Foundation, version 3 or any later version.
They come WITHOUT ANY WARRANTY, including the implied warranties of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the archive's
NOTICES directory for dependency licenses and exceptions.

CLAW's own code is available under MIT. Original assets and documentation
are available under CC BY-SA 4.0. Both are free of charge. Resources from
other mods remain subject to their authors' terms. See the [GPL text](LICENSE), [original grants](development/docs/licensing.md)
and individual notices for [CLAW](development/claw/LICENSE),
[VR Body](development/claw%20vr/LICENSE) and the
[Morphbench editor](development/morphbench-plugin/LICENSE).
