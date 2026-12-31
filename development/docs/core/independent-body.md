# CLAW-015 independent body

Two separate outcomes matter. A player can install without Elegant if all
resources resolve locally. DP clearance additionally requires checking the
origin of every distributed derivative, including geometry and morphs.

## Current coupling

- The donor inputs documented in `development/claw/resources/donors/README.md`
  include both Elegant bodies. The two source meshes may be hosted under
  limited permission. Do not copy Elegant textures into CLAW.
- The 0.15.0 RC5 SE and VR archives ship NIFs but no DDS. Changing the
  installer alone leaves unresolved materials on a clean profile.
- `CoatLibrary.h` maps 12 named surfaces and uses head UVs for VR ears
  and split chest geometry. The current randomized CoatLibrary.xml is
  tied to a specific source archive. Treat those names as one layout.

## Proposed migration

1. Prototype a stock Skyrim werewolf using the player's local game assets.
   Inspect actual SE and VR shapes, shaders, UVs, skin weights and skeleton
   bindings before deciding what can be reused. Keep game assets out of Git.
   Compare this route with a newly authored, rights-cleared body if the
   stock layout cannot support distinct silhouettes or first-person geometry.
2. Start with one neutral coat. Map surfaces by body layout and use its
   native materials as fallback. Verify every populated shader slot through
   MO2 VFS without Elegant. Reject missing assets and references to its paths.
3. Regenerate TRI deltas, fur masks, physics weights and first-person splits
   against the chosen topology. Never reuse old vertex indices by count alone.
   Verify wrists, near-camera clipping, both sexes and coat persistence.
4. Keep the existing Elegant layout available only by explicit selection
   with player-provided files. A bundled optional derivative still counts
   for DP. Review rights before shipping any compatibility package.
5. Test clean default installs, upgrade with Elegant present and removal
   on disposable saves. Verify fallback after reload, then update FOMOD,
   installation guide and Nexus requirements together.

## Stock asset inspection, 2026-12-31

Wrye Bash 315 read the installed Skyrim - Meshes0.bsa and Meshes1.bsa
for SE and VR. Both copies of actors/werewolfbeast/character assets/
malebodywerewolf_1.nif have SHA-256
`f2f2bb21ea1a7ef4e41438176f7c60c696ddc01200c4097c0ed54c522a7cc2f1`.
No separate female body was found in that directory. All 13 distinct
nonempty texture paths returned by the MorphBench 0.11.0 PyNifly reader
resolve in each edition's stock texture BSAs.

| Shape | Vertices | Triangles | Bones |
|---|---:|---:|---:|
| WereWolfLow01:0 | 2480 | 3835 | 58 |
| WereWolfLow01:1 | 2331 | 3117 | 31 |
| WereWolfLowHead01 | 1774 | 2610 | 11 |
| WereWolfTeeth | 827 | 1322 | 2 |
| EyesMaleWerewolfBeast | 76 | 116 | 1 |

Prototype against the installed body first. Both torso shapes reference
hands and forearms. The first references fingers, with left/right
abbreviations opposite the long names. Resolve by full name and check
actual motion. Neither torso lists breast or belly bones. Separate head,
teeth and eyes permit a first-person visibility experiment. Verify neck
coverage before adopting it. Generate new deltas for both torso layers
and check seams before adding female-specific weighting. No in-game stock
body result or redistribution clearance is implied.

## Elegant compatibility

Credit Wolflady500 and KaienHash. The project may keep the two approved
source meshes and distribute necessary modified geometry under the existing
arrangement. Players supply Elegant textures separately. Never bundle them.
The author accepted the corrected package on 2026-11-11. This does not
establish permission for DP or a standalone replacement based on Elegant.
See [source terms](../../claw/resources/donors/README.md) and
[current permissions](https://www.nexusmods.com/skyrimspecialedition/mods/93336).
