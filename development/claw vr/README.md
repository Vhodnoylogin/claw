# CLAW VR

CLAW VR extends the main mod with the player's first-person werewolf body and
optional contact integration. [CLAW](../claw/README.md) and VRIK are required.
HIGGS is optional for hand interaction. CBPC is required for the CBPC collision
profile. The main mod owns the common werewolf anatomy, matrices, coat routing
and native runtime. The add-on reuses those resources and the installed
Elegant texture dependency.

| Task | Source |
| --- | --- |
| Build the add-on | [VR body builder and packaging](src/components/vr-body/README.md) |
| Qualify the geometry and first-person body | [Technical notes](../docs/vr/vr-body.md) |
| Inspect both body families and contact | [Saved test scenes](test/resources/inspection/vr-addon/README.md) |
| Continue development | [Graph and acceptance evidence](../../architecture/graph/README.md) |

From the repository root, run python -B development/tools/build/build.py test-vr. Run
python -B development/tools/build/build.py vr --help for exact archive inputs and an
external output path. The diagnostic scenes use the TEST VR stand and
disposable actors. Generated archives and sessions stay outside Git.
