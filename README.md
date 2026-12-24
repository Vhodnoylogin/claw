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

    python -B development/tools/build/build.py test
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

develop contains development work. Released builds and their source revisions
are available from [GitHub Releases](https://github.com/Vhodnoylogin/claw/releases)
and [Nexus Mods](https://www.nexusmods.com/skyrimspecialedition/mods/194798).

## License

CLAW's own code is available under MIT. Original assets and documentation
are available under CC BY-SA 4.0. Both are free of charge. Resources from
other mods remain subject to their authors' terms. See [LICENSE](LICENSE).
