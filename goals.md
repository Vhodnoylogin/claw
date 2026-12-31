# CLAW goals

Keep IDs stable. Dates use YYYY-MM-DD in the owner's local time. Leave completedOn empty until verified. A null targetVersion means no release assignment. Game versions identify test targets. Controller bindings and gameplay mechanics remain outside VR Body.

```json
{
  "dateZone": "Europe/Moscow",
  "goals": [
    {
      "id": "CLAW-001",
      "goal": "Tune breast and abdomen settling during stops and turns. Preserve resting sag.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "SE 1.7.104"
      ],
      "status": "in_progress",
      "completedOn": ""
    },
    {
      "id": "CLAW-002",
      "goal": "Expand coat variation and verify persistence and fallback when optional textures are missing.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "SE 1.7.104",
        "VR 1.4.15"
      ],
      "status": "planned",
      "completedOn": ""
    },
    {
      "id": "CLAW-003",
      "goal": "Verify the current Earn Your Shape morph after a change and reversal through existing game interfaces. No dedicated integration.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "SE 1.7.104",
        "VR 1.4.15"
      ],
      "status": "planned",
      "completedOn": ""
    },
    {
      "id": "CLAW-004",
      "goal": "Test transformation mods individually. Report versions, load order, conflicts, verdict and possible remedies. No patches.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "SE 1.7.104",
        "VR 1.4.15"
      ],
      "status": "planned",
      "completedOn": ""
    },
    {
      "id": "CLAW-005",
      "goal": "Compare both tracked hands and paws when reaching the floor standing and crouching.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "VR 1.4.15"
      ],
      "status": "in_progress",
      "completedOn": ""
    },
    {
      "id": "CLAW-006",
      "goal": "Check the first-person view in a physical headset with a large female chest while looking down and reaching forward.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "VR 1.4.15"
      ],
      "status": "planned",
      "completedOn": ""
    },
    {
      "id": "CLAW-007",
      "goal": "Verify VRIK calibration across repeated transformations and restoration of human settings.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "VR 1.4.15"
      ],
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "dev/vr-floor-reach a33c4e0 lifecycle-016.json"
    },
    {
      "id": "CLAW-008",
      "goal": "Verify CBPC registration, touch events and no-contact controls.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "VR 1.4.15"
      ],
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "dev/vr-floor-reach f4fb940 interaction-016.json",
      "scope": "Chest receiver with near and far controls. Reactivation after a second cast remains unverified due to combat."
    },
    {
      "id": "CLAW-009",
      "goal": "Test HIGGS and PLANCK interaction with NPCs separately from CBPC events.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "VR 1.4.15"
      ],
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "dev/vr-floor-reach f4fb940 interaction-016.json"
    },
    {
      "id": "CLAW-010",
      "goal": "Reload saves in both forms and verify body, coat, viewpoint and hands.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "VR 1.4.15"
      ],
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "dev/vr-floor-reach a33c4e0 lifecycle-016.json"
    },
    {
      "id": "CLAW-011",
      "goal": "Improve human-to-werewolf body mapping.",
      "createdOn": "2026-12-31",
      "targetVersion": null,
      "gameVersions": [
        "SE 1.7.104",
        "VR 1.4.15"
      ],
      "status": "deferred",
      "completedOn": ""
    },
    {
      "id": "CLAW-012",
      "goal": "Obtain a Nexus policy decision on a separate cosmetic anatomy add-on before considering development.",
      "createdOn": "2026-12-30",
      "targetVersion": null,
      "gameVersions": [],
      "status": "awaiting_reply",
      "completedOn": ""
    },
    {
      "id": "CLAW-013",
      "goal": "Make CLAW (194798) and VR Body (200419) eligible for Nexus Donation Points. Assess each page separately.",
      "createdOn": "2026-12-31",
      "targetVersion": null,
      "gameVersions": ["SE 1.7.104", "VR 1.4.15"],
      "status": "blocked",
      "completedOn": "",
      "policy": "https://help.nexusmods.com/article/68-donation-points-system-terms-of-service",
      "blocker": "Elegant (93336) disallows DP for asset reuse. Permission to host two source meshes does not cover DP.",
      "acceptance": [
        "Obtain explicit DP permission covering both pages and derived meshes or replace restricted content with cleared assets.",
        "Document rights for every distributed third-party input including XP32 skeleton (1988) and bundled code. Distinguish external requirements from redistributed assets.",
        "Verify credits, notices and final archive contents for each page. Retest changed packages. Record eligibility separately from enrollment."
      ]
    },
    {
      "id": "CLAW-014",
      "goal": "Resolve Wrye Smash old form warnings in CLAW.esp and CLAW - OBody Integration.esp. Verify TES4 and ARMA against SSE format 44, preserve record IDs and validate both FOMOD paths in Wrye Bash and in game.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": ["SE 1.7.104", "VR 1.4.15"],
      "status": "in_progress",
      "evidence": "dev/sse-form-version 91b9450, form44-se.json. Fix 8077877 removes obsolete MO2T/MO3T from ARMA 000CDD87. Wrye Bash 315 cleared both warnings. SE 1.7.104 passed base (83 steps) and OBody NG 5.2.2 with SKSE Menu Framework 3.18 (85 steps twice). Quest running confirmed. VR 1.4.15 virtual Vive, dev/sse-form-version 78767e2 form44-vr.json. Both ESPs passed together twice with OBody 4.4.3, 44 and 45 steps, including quest running on repeat. Combined candidate and VR without OBody pending.",
      "completedOn": "",
      "source": "https://www.nexusmods.com/skyrimspecialedition/mods/194798?tab=posts&comment_id=182913252"
    },
    {
      "id": "CLAW-015",
      "design": "development/docs/core/independent-body.md",
      "prototype": "dev/stock-body 5278d89, development/docs/core/stock-coats.md. Local stock NIF with 2 Diverse Werewolves Collection and 5 Werewolf Colour Sync variants. Offline geometry checks and 18 missing-map controls passed. VFS, UV seams, rendering, morphs and physics pending.",
      "goal": "Remove Elegant Werewolf Replacer (93336) as a required dependency of CLAW and VR Body.",
      "createdOn": "2026-12-31",
      "targetVersion": null,
      "gameVersions": ["SE 1.7.104", "VR 1.4.15"],
      "status": "in_progress",
      "completedOn": "",
      "acceptance": [
        "Build the default bodies, morphs and materials without Elegant source files or derived assets. Document provenance and check CLAW-013 separately.",
        "Resolve every default texture and coat fallback without Elegant. Remove mandatory installer, guide and Nexus requirements after verification.",
        "Test clean installs without Elegant in SE and VR for both sexes, player and NPC transformations, coat persistence, physics, hands and first-person visibility.",
        "Keep any Elegant compatibility optional and verify its installation and removal independently."
      ],
      "deferredChecks": {
        "resumeAfterRelease": "0.16.0",
        "checks": [
          "Test all seven stock coat variants in game (two Diverse Werewolves Collection and five Werewolf Colour Sync).",
          "Assess whether the same textures work on the permitted Elegant meshes."
        ]
      }
    },
    {
      "id": "CLAW-016",
      "goal": "Use one VR installation for both player bodies. Select by the actual player's sex at transformation without replacing files or adding equipment.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": ["VR 1.4.15"],
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "development/claw vr/test/resources/inspection/vr-addon/dispatch-016.json and player-selection-016.json. ARMA alone did not select the player geometry. The same VR Standard install passed disposable male and female games with five complete mesh inventories each and human calibration restored. A physical headset review is separate."
    },
    {
      "id": "CLAW-017",
      "goal": "Ship one ESP per archive. Detect OBody automatically and let the VR FOMOD choose only Standard or CBPC contacts.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": ["SE 1.7.104", "VR 1.4.15"],
      "status": "in_progress",
      "completedOn": ""
    },
    {
      "id": "CLAW-018",
      "goal": "Check technical coexistence with idle OStim Standalone VR during ordinary transformations. Record versions, file providers and test limits. No OStim dependency, integration or scenes in either CLAW package.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": ["VR 1.4.15"],
      "source": "https://www.nexusmods.com/skyrimspecialedition/mods/200419?tab=posts&comment_id=182909796",
      "status": "in_progress",
      "completedOn": ""
    },
    {
      "id": "CLAW-019",
      "goal": "Create a separate, optional adult add-on with OStim and OCreatures integration in the future. Keep both CLAW and VR Body independent and usable without it.",
      "createdOn": "2026-12-31",
      "targetVersion": null,
      "gameVersions": [],
      "status": "deferred",
      "completedOn": "",
      "scope": "Outside 0.16.0. Distribution policy review is tracked in CLAW-012. Game editions and a release date have not been selected."
    }
  ]
}
```
