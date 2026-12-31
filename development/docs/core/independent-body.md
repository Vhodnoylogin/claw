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

No default asset source has been selected or qualified yet.
