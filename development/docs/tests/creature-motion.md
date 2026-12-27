# Creature motion and joint frames

The [measurements](../../claw/test/resources/physics/motion-015.json) cover the CLAW 0.15 development packages with MorphBench 0.11.0. Distances use Skyrim game units. The Skyrim VR tests used a virtual Vive.

## Repeating the comparison

Use an isolated test profile and Skyrim Autotest through the shared launch queue. Start with the SE base with both motion options off. In VR install the matching add-on over that base. The ordinary wolf and the male werewolf NPC in this comparison have no CLAW FSMP or CBPC overlay. The separate SE player runs use both FSMP options.

The test helpers are in [integration](../../claw/test/python/integration).

1. Use `creature_fixture.build` on the installed master for that edition. The two disposable references are 900 (ordinary wolf) and 901 (male werewolf), hexadecimal local IDs. Limit push permission to those two references in the generated plugin. Their scale in these samples was 1.20 and 1.13 respectively. Verify plugin, race, cell, base and runtime handle before comparing poses.
2. Pin the winning meshes, skeletons, animation HKX, TRI and matrix parts. Use MorphBench to open each mesh with its own skeleton, then open its HKX explicitly. Keep the local capsule endpoints, radius and bone-relative rigid transform from that model. Generate reference vertices with `creature_motion.reference`. Compare actual VFS hashes from the same session before using a reference.
3. Call `creature_motion.steps` without inventories to discover the runtime spelling and path. Pass the observed matches back for a second scene with idle and push samples. The stored name `body` was interned as `BODY` in both games. Match dimensions, skinned state and exact path, then verify triangle fingerprint and palette slots. Include the owned world startup and normal managed shutdown appropriate for the edition. Reject a failed exit, changed saves or incomplete restoration.
4. Bracket motion with `morph_reads` for the actual TRI channels. Use the full vector with `creature_readback.with_morphs`, then `compare`. On SE check the aggregate and per-key values from the SKEE observer. In VR the per-key readings alone can only explain this isolated fixture. Other mods can contribute to the same channels.
5. Match lighting observations to the previous request with `measured_pass`. Require its frame, buffers and palette to agree. A CPU vertex or lighting pass alone cannot prove a visible pixel. Keep missing skin slots at their original indices. A vertex with any unresolved influence has no pose prediction.

## Findings

On both editions the ordinary wolf matched its NIF. The live werewolf had 18 changed points out of 112. The fixture's NPC weight 100, default HIMBO profile and no human inputs independently predicted `CLAWTorsoGirth=0.125` as the only nonzero output. At weight 50 the same matrix returned zero. All 24 channels read through `CLAW.Distribution` matched before and after movement. In VR one initial sample before key readback matched the unmodified file. All subsequent samples matched the deformed TRI exactly at float32 precision.

For a detached body compare only local dimensions. When membership is `cell_world`, world endpoints come from the measured rigid body and scaled local points. During get-up the pose of the animated head differed from the rigid body by over 200 GU. Using the animated bone as a substitute would misplace the capsule. The signed distances in the summary use only fully resolved sampled vertices. They describe the effect of switching transforms and do not establish surface contact.

## SE joints

Generate the paired reference with the same NIF, HKX, installed XML and attached parent. Request FSMP 1.0.1 with `gravity_scene.py --solver-version 1.0.1`. Check file pins, body ownership, limits and springs with the ordinary gravity readback. Use `fsmp_frames.compare_frames` for both ends of every joint. For these translation-only center-of-mass transforms the expected local translation is `actorScale * (nodeTranslation - center)`. Reject unknown rotations of the center frame, invalid transforms, repeated steps or rearming mid-series. The 22 complete solver steps yielded 154 endpoint comparisons.

An earlier SE attempt exited abnormally after sampling. An initial VR attempt lacked the explicit fixture allowlist. Both were restored and excluded. The measurements above use successful replacement sessions only.
