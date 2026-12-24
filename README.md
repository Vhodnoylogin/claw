# CLAW development workspace

Inside `development/`, each module keeps code in `src/`, checks and fixtures in `test/` and authored inputs in `resources/`.

| Directory | Contents |
| --- | --- |
| [common part](development/common%20part/README.md) | Shared C++ projection and matrix ABI, compiled by the game and editor. |
| [claw](development/claw/README.md) | Main mod, SKSE runtime, Papyrus, authoring tools and Morphbench editor. |
| [claw vr](development/claw%20vr/README.md) | First-person assets, VR dispatch and inspection scenes. Requires CLAW. |
| [release-builder](development/release-builder/src/) | Core and VR archive builders, provenance checks and package tests. |
| [Architecture graph](architecture/graph/README.md) | Development graph and versioned evidence. |

See [build instructions](development/docs/core/rebuild.md), [engineering notes](development/docs/maintenance.md) and [formal models](architecture/verification/README.md).

Run these commands at the repository root with Python 3.12. Archive inputs and output paths should be absolute.

    python -B build.py test
    python -B build.py test-vr
    python -B build.py test-release
    python -B build.py prepare-core --help
    python -B build.py package-core --help
    python -B build.py vr --help
    python -B build.py package-vr --help

The core and VR test commands replace the former per-module build scripts. The vr action prepares resources and package-vr creates the candidate archive.
For offline native tests configure CMake with -DCLAW_BUILD_TESTS=ON -DCLAW_BUILD_PLUGIN=OFF and run CTest in the generated build tree.

develop contains development work. Released builds and their source revisions
are available from [GitHub Releases](https://github.com/Vhodnoylogin/claw/releases)
and [Nexus Mods](https://www.nexusmods.com/skyrimspecialedition/mods/194798).
