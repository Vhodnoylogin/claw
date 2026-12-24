# CLAW development continuity

Updated 14 December 2026. The [dependency graph](dependency-graph.json)
contains stable IDs, source scopes and evidence references. This index
helps a new contributor find the corresponding implementation and scene.

| Area | Implementation | Current evidence and next obligation |
| --- | --- | --- |
| Core anatomy and projection | [Main mod](../../development/claw/README.md), [matrix contract](../../development/docs/core/matrix-contract.md), and [shared chest split](../../development/docs/core/core-chest-split.md) | CLAW 0.14 builds the chest as a distinct part of the body and preserves intended source materials, skinning and TRI routing. The shared design applies to SE and VR. A current SE split-chest and automatic-coat scene was verified. The public 0.13.0 release remains independently versioned. |
| Hair and skin appearance | CLAW regional coat and body-family features, controlled [colour scenes](../../development/claw/test/resources/inspection/regional-coats/README.md) | Skin selects the body coat, hair influences head and fur, and deterministic selection varies eligible patterns per actor. Installed assets are external. Technical checks compared three HIMBO variations with both Elegant 2K and 4K, matching input, morph outputs and selected materials, and observed transformation and native return. Earlier 3BA runs provide separate scoped evidence. |
| VR first-person body | [Add-on source](../../development/claw%20vr/src/components/vr-body/README.md) and [HIMBO and 3BA mirrors](../../development/claw%20vr/test/resources/inspection/vr-addon/player-mirror/README.md) | The add-on reuses the main mod and VRIK. A remaining visual obstruction occurs with lowered view despite the head, muzzle and eyes being culled. The headset scene and fresh per-eye evidence remain open. |
| CBPC contacts | [Wand and receiver scene](../../development/claw%20vr/test/resources/inspection/vr-addon/collider-showcase/npc-private-right-nose-0140.json) and [detached host checkpoint](../../development/tools/contact-host/README.md) | Ordinary opt-in registered separate player and NPC slots. A single private nose sphere received six right-hand events after attachment and zero beforehand. The full separation and re-entry controls still require a live result. The assembled production bank stopped at the NPC left ear's skin/attachment identification. Prove the two frame sources and their phase relationship without using one as a substitute for the other. |
| FSMP | Main-mod motion components and [player/NPC routing](../../development/claw%20vr/test/resources/inspection/vr-addon/player-npc-tail-routing-0140.json) | VR routes optional inherited tail physics to NPCs. The player path disables FSMP on its own body. Registration and selected configuration were confirmed within scoped samples. Actual NPC solver movement and mixed provider lifecycle require the matching motion witness. |
| Shutdown | [Appearance ownership source](../../development/claw/src/cpp/include/claw/Appearance.h) | In two pinned VR variants the native process exited with code 0 and the test profile restored after the CLAW shutdown fix. The evidence covers the exact reproduced native fault and console quit. Dedicated headset input and unrelated shutdown cases remain separate obligations. |
| Tools | [Provider edges](dependency-graph.json) | Morphbench authors and fits colliders against the same NIF/TRI/skeleton used by the test. Skyrim Autotest identifies recipients, actual motion and contact. MO2 API Bridge supplies active profile and VFS evidence. Game and diagnostic tool logs stay local. |
| Compatibility backlog | Search the dependency graph for the external werewolf model/texture support feature. | Future CLAW 0.15 work covers Werebeast Colour Sync, with external model and texture experiments including Fluffworks. Preserve the separate influence of skin and hair and note the specific shader/mesh assumptions. |

## Pick up development

Run the core and add-on source tests. Then read the latest checkpoint for
the feature and follow the unresolved obligation and issue IDs. Start from
the checked-in scene and keep its intended configuration and ownership
controls. A completed isolated test applies only to its exact subject.
Do not treat a refusal, provider registration, a loaded mesh or a static
offline fit as proof of an in-game claim outside that scope.
