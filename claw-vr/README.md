# CLAW VR

CLAW VR extends the main mod with the player's first-person werewolf body and
optional contact integration. [CLAW](../claw/README.md) and VRIK are required.
HIGGS is optional for hand interaction. CBPC is required for the CBPC collision
profile. The main mod owns the common werewolf anatomy, matrices, coat routing
and native runtime. The add-on reuses those resources and the installed
Elegant texture dependency.

| Task | Source |
| --- | --- |
| Build the add-on | [VR body builder and packaging](src/main/components/vr-body/README.md) |
| Qualify the geometry and first-person body | [Technical notes](src/main/docs/vr-body.md) |
| Inspect both body families and contact | [Saved test scenes](src/test/resources/inspection/vr-addon/README.md) |
| Continue development | [Graph and acceptance evidence](../graph/README.md) |

From the repository root, run python -B claw-vr/build.py test. Run
python -B claw-vr/build.py package --help for exact archive inputs and an
external output path. The diagnostic scenes use the TEST VR stand and
disposable actors. Generated archives and sessions stay outside Git.
