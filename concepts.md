# CLAW product concepts

**A transformation should change the character's form while preserving their identity.**
Players should recognize their character and individual NPCs as werewolves.
In VR, the player should also feel that the body they see is the one they control.

These are enduring design goals and ways to judge the product. They do not certify
a particular build. Track dated tasks, evidence and completion in [goals.md](goals.md).

## [CLAW](development/claw/README.md) — character identity in SE and VR

The main mod owns the shared werewolf appearance for the player and NPCs.
It must work without the first-person VR add-on.

| Responsibility | How to judge it |
| --- | --- |
| Body and proportions | Compare two characters with different builds. Their wolf forms should reflect those differences. Change and reverse a supported human morph. The next transformation should follow the current value without accumulating earlier changes. |
| Coat and facial features | Vary skin tone and hair colour separately. The coat and head should reflect the relevant inputs within the available palette. A missing optional texture should leave a complete base coat. |
| Individual state | Alternate between actors, transform twice and reload each form. Each actor should retain their own appearance. Reverting should preserve human edits. A new game in the same process must start with the new character. |
| Optional physics | After turning and stopping, enabled areas should settle into their resting shape. Disabling an effect should preserve the character's build and coat. |
| Compatibility | Read current values through shared game interfaces. A character changed by a supported external mod should look like one with equivalent native inputs. Missing optional providers must leave ordinary transformations usable. |

## [CLAW VR Body](development/claw%20vr/README.md) — first-person embodiment

The add-on presents the same character through the headset. CLAW determines
appearance. VR Body fits that appearance to the tracked player and VRIK.

| Responsibility | How to judge it |
| --- | --- |
| Body selection | With one installation, transform male and female players. The visible body and coat should agree with the current character, including after loading or starting another game. |
| View and posture | Look down, turn, crouch and stand. The viewpoint should follow the head. The torso and feet should stay aligned with the player. Neither eye should see inside the neck or fur. Check different chest sizes. |
| Paws | Reach to the floor and operate each controller separately. Compare both paws with the tracked hands and finger motion available in human form. |
| Optional interactions | Check CBPC touch and separation against a no-contact control. Independently check HIGGS and PLANCK interactions with objects and NPCs. A registered collider alone proves neither result. |
| Reversibility | Repeat transformations and reload in either form. Human height, camera and hands should return to their original calibration without drift or persistent wolf settings. |

Combat damage, powers and controller bindings belong to gameplay systems.
Test them separately when diagnosing a symptom. A successful strike does not
establish that the visible fingers or contact regions work.

## [Shared projection](development/common%20part/README.md) — consistent shape calculation

Translate human measurements into wolf morphs using editable matrices. Keep
the calculation independent of game state. For identical normalized inputs,
availability flags and coefficients, native code and the editor should agree
within the projection contract's rounding rules.

## [Morphbench plugin](development/morphbench-plugin/README.md) — authoring and inspection

Let authors compare a human and wolf side by side, isolate the effect of one
slider and tune how it transfers. Exporting and reimporting a matrix should
reproduce the same pair. Confirm the result in game with matching inputs.
Players do not need the editor.

## Product boundaries

Build tools package the player installation. Test scenes supply controlled
conditions and must never repair that installation. Judge the shipped archives
with and without optional features. A preview cannot establish headset comfort,
and a successful load cannot establish correct appearance or interaction.
