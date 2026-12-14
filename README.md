# CLAW development workspace

This repository contains three separately maintained parts.

| Directory | Contents |
| --- | --- |
| [claw/](claw/README.md) | Main mod, shared native runtime, models, morph matrices, coat selection, and SE acceptance fixtures. |
| [claw-vr/](claw-vr/README.md) | Optional add-on, first-person body and installer tooling, and VR acceptance scenes. Requires the main mod. |
| [graph/](graph/README.md) | CLAW's portable development graph and evidence index. |

Run python -B build.py test for the main mod and python -B claw-vr/build.py test
for the add-on. Use separate generated output directories. Live sessions,
game saves, screenshots, tool logs and crash dumps are local.

develop contains development work. Released builds and their source revisions
are available from [GitHub Releases](https://github.com/Vhodnoylogin/claw/releases)
and [Nexus Mods](https://www.nexusmods.com/skyrimspecialedition/mods/194798).
