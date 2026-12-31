# CLAW goals

Keep IDs stable. Dates use YYYY-MM-DD in the owner's local time. Leave completedOn empty until verified. A null targetVersion means no release assignment. Game versions identify test targets. Controller bindings and gameplay mechanics remain outside VR Body.

```json
{
  "dateZone": "Europe/Moscow",
  "goals": [
    {
      "id": "CLAW-021",
      "goal": "Verify persistent RaceMenu skin and hair across two VR transformations and a second New Game. Separate scripted tint loss from coat selection, preserve intentional edits.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": ["VR 1.4.15"],
      "status": "in_progress",
      "completedOn": "",
      "evidence": "development/docs/tests/rc5-0.16.0.md. Scripted skin reset and BODY diffuse change reproduced in RC5. In RC6b all 13 diffuse paths persisted across two transformations in the second New Game. Persistent RaceMenu edits remain open. See development/docs/tests/rc6-0.16.0.md."
    },
    {
      "id": "CLAW-020",
      "goal": "Investigate left paw damage in VR. Compare target health for matched left and right strikes with and without VR Body and PLANCK. Separate input, hit events and damage.",
      "createdOn": "2026-12-31",
      "targetVersion": null,
      "gameVersions": ["VR 1.4.15"],
      "status": "deferred",
      "completedOn": ""
    },
    {
      "id": "CLAW-001",
      "goal": "Tune breast and abdomen settling during stops and turns. Preserve resting sag.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "SE 1.7.104"
      ],
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "development/claw/test/resources/physics/settling-016.json and compatibility/rc2-016.json, 3ba-turns and himbo. Horizontal residuals decreased in 1,620 isolated comparisons. Vertical replays matched RC1. Stock FSMP 4.1.1 supplied the expected constraints and 40 motion samples per body across four observed turns each. The game trials do not measure subjective motion quality."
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
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "CoatMappingTests.cpp covers 48 skin/hair groups x 256 identities and 62 regional pairs from 10 external sets. CoatLibraryTests.cpp checked 90 omissions each at 2K and 4K. development/claw/test/resources/compatibility/rc2-016.json records matching resources on 13 surfaces before and after reload in SE and VR, the mixed Timber and Valley Brown case in SE and base-only fallback in both editions.",
      "scope": "Game testing of the seven prototype coats and the Elegant texture comparison are postponed until after 0.16.0. See CLAW-015."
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
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "development/docs/tests/compatibility-0.16.0.md and rc1-016.json, rc1ey-current in SE and VR. EYS 0.4.0 changed the current source twice. Both games used the latest value and reverted after load."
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
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "development/docs/tests/compatibility-0.16.0.md, rc1gr-manager, rc1mt-stock, rc1mt-manager and rc1mt-off. Growl 3.7.2 passed the werewolf path. Moonlight Tales Mini 1.25 conflicts by default. Directly disabling its appearance recovered both editions. No patch or verified menu route."
    },
    {
      "id": "CLAW-005",
      "goal": "Compare both tracked hands and paws when reaching the floor standing and crouching.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "VR 1.4.15"
      ],
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "development/docs/tests/compatibility-0.16.0.md, rc1-reach. Left and right VR wrists tracked low controllers in both postures within 3.52 game units vertically. Physical fingertip contact was not measured."
    },
    {
      "id": "CLAW-006",
      "goal": "Check the first-person view in a physical headset with a large female chest while looking down and reaching forward.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": [
        "VR 1.4.15"
      ],
      "status": "in_progress",
      "completedOn": "",
      "evidence": "development/claw/test/resources/compatibility/rc2-016.json, cbbe-0 and cbbe-1. The tracked virtual headset covered forward reach and three pitches. Twelve player vertex changes matched the female TRI within 0.000005 game units. VR height and rigid neck measurements are in development/claw/test/resources/compatibility/vr-motion-016.json. In a physical headset check vertical head lift separately from chin rotation, crouch and return after sustained movement. RC4 physical headset showed loss of the torso when looking down. RC5 reproduces a 22.16 GU increase in camera to Spine2 forward distance from standing to low crouch. See development/docs/tests/rc5-0.16.0.md. RC6b reduced this to 15.39 GU. Physical verification remains open. See development/docs/tests/rc6-0.16.0.md."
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
      "evidence": "development/docs/tests/compatibility-0.16.0.md, rc1-repeat. Both cycles returned six VRIK settings to the human values."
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
      "evidence": "development/docs/tests/compatibility-0.16.0.md, rc1cb-cbpc and rc1cb-reactivate with CBPC 1.7.3. With CBPC 1.8.2 see development/claw/test/resources/compatibility/vr-reselection-016.json for RC4 callbacks after changing sex before the first transformation and the male chest controls.",
      "scope": "Two casts with near and far chest controls, 429 and 908 callbacks captured, zero in both human windows."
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
      "evidence": "development/docs/tests/compatibility-0.16.0.md, rc1npc-npc. HIGGS 1.10.10 and PLANCK 0.8.3 registered a head grip, relative movement and release."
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
      "evidence": "development/docs/tests/compatibility-0.16.0.md, rc1-wolf and rc1-human. Both loads changed the world generation in the same process and retained the expected form."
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
      "status": "completed",
      "evidence": "development/docs/tests/compatibility-0.16.0.md and rc1-016.json. Wrye Bash 315 flagged all four 0.15.0 controls and neither RC1 plugin. Both retained ESPs use Form 44. SE and VR were checked with and without OBody. The former integration quest is in CLAW.esp.",
      "completedOn": "2026-12-31",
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
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "development/docs/tests/compatibility-0.16.0.md, rc1-016.json. One ESP per RC1 archive. Both VR options were used in game. OBody detected in both games, wild NPC assignment directly observed only in SE."
    },
    {
      "id": "CLAW-018",
      "goal": "Check technical coexistence with idle OStim Standalone VR during ordinary transformations. Record versions, file providers and test limits. No OStim dependency, integration or scenes in either CLAW package.",
      "createdOn": "2026-12-31",
      "targetVersion": "0.16.0",
      "gameVersions": ["VR 1.4.15"],
      "source": "https://www.nexusmods.com/skyrimspecialedition/mods/200419?tab=posts&comment_id=182909796",
      "status": "completed",
      "completedOn": "2026-12-31",
      "evidence": "development/claw/test/resources/compatibility/ostim-files-016.json and rc2-016.json, ostim-male and ostim-female. Both VR players transformed and returned with OStim Standalone 7.5.2a and VR 7.5.2a-2. The quest was running, the runtime and API versions matched and the thread count was zero at all three observations in each run. No scenes, body replacement or OCreatures tested."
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
