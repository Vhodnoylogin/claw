# CLAW 0.16.0 RC4

See [compatibility and test results](compatibility-0.16.0.md) for the tested
versions, the Moonlight Tales Mini conflict and outstanding checks.

RC4 keeps the exact RC2 core. Only the VR archive changed. See the
[VR motion measurements](../../claw/test/resources/compatibility/vr-reselection-016.json)
for the current hashes. Use the RC2 replay tool below only with RC2.

## Changes for players

**CLAW core.** Werewolves can show more combinations of head and body
colours with the existing optional coats. The mapping covers 62 combinations,
up from 43. If the optional textures are missing, CLAW uses the base Elegant
materials. In SE, breast and abdomen motion settles sooner after turns while
keeping the same resting sag. OBody NG users can remove the extra installer
step. CLAW detects OBody automatically.

**VR Body.** A single installation works for male and female characters.
Transforming selects the body for the current character. Choose the standard
body or add CBPC touch detection and female breast motion during installation.
The latter uses the installed Breast preset on both P1 nodes. It checks
for a loaded provider and compatible native Papyrus functions instead of
restricting CBPC to two historical DLL hashes. This does not guarantee
compatibility with every version. When the player changes sex during
character creation, an unused human contact binding can now follow that
selection before the first transformation. NPC bindings and active wolf
colliders do not use this path. The add-on uses one
ESP for either choice. The basic transformation also worked with OStim idle
in the tested profile. OStim scenes are outside the scope of this release.

**Both archives.** The plugins now use Form 44. The matching 0.16.0 core
is required for VR Body. Elegant Werewolf Replacer is still required.
The first-person view with a large female chest awaits a physical headset
check. Virtual controller tests verified the morph and camera positions.

## Upgrading

Replace the previous installations completely so that old files cannot
override the new ones. Do not mix the 0.15.0 and 0.16.0 archives.
Use a separate profile and a new save for testing. Keep old saves with
their original installation if they use either retired integration ESP.
Removing an active quest from an existing save has not been qualified.

## Installation

Install the core after the required body resources and Elegant. Choose the
two human body families you actually use. The core contains one plugin,
`CLAW.esp`. A built-in quest checks for OBody NG and asks the provider to
assign eligible wild werewolves. The provider controls eligible presets,
exclusions and existing assignments. There is no OBody checkbox or master.

In SE the optional **abdomen** and **breast** switches remain independent.
A compatible FSMP installation is required for either switch. With both
off, the core uses the regular body. With either on, the reader waits for
both game data and the FSMP startup signal, then checks the active body
and the selected files. It chooses the full weighted model for each
applicable sex once in memory. The engine uses that model when it builds
an actor. The reader leaves an unknown body alone.

In VR leave both SE switches off. Install the matching VR Body after the
core, VRIK, XP32 and optional CBPC. Enable `CLAW - VR Body.esp` after
`CLAW.esp`. Let VR Body win the DLL and first-person files. Choose **Standard
body** or **CBPC touch detection**. The latter also needs the VR Body
skeleton to win. Reinstall the whole add-on when changing the option.
Do not enable the old `CLAW - Physics.esp` or `CLAW - OBody Integration.esp`.

## What was measured

In three [diagnostic runs](../../claw%20vr/test/resources/inspection/vr-addon/dispatch-016.json)
the engine picked the correct sex index on the armor addon. Skyrim VR
still loaded a 1,997-vertex mesh from the common player path. An additional
armor on the hands slot produced another copy of the same geometry.
Neither diagnostic armor nor its equip script ships with the candidate.

The installed `1stperson_werewolf_hands.nif` now contains a single hidden
template. CLAW uses the actor's sex when the engine attaches a new player
body. It validates the template and removes the unused shapes on that
instance before exposing the chosen set to VRIK, morphs, coat and optional
contacts. It leaves the shared resource, inventory, game files and NPCs
alone. A new character can change sex after the initial automatic family
assignment, before the first transformation. Explicitly bound and restored
morph policies retain their binding.

The [same-install test](../../claw%20vr/test/resources/inspection/vr-addon/player-selection-016.json)
checked five inventories per sex in two disposable RC1 games. Both kept
ten shapes with `appCulled=false`. The head and tail tip participate in model
identity and the contact model depends on its shape roster. A torso that
follows the headset can turn with the user. Tail visibility during a turn
has not been established.

| RC1 player | Attached shapes | Hidden vertices / total | Hidden triangles / total | HEAD block bytes | All hidden block bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Male | 22 | 31,224 / 100,046 | 37,291 / 112,498 | 772,699 | 2,686,342 |
| Female | 21 | 26,889 / 99,191 | 32,376 / 110,738 | 688,599 | 2,290,899 |

The shared file is 17,871,914 bytes before player selection.
Run [template_cost.py](../../claw%20vr/test/components/vr-body/template_cost.py)
with the installed NIF, the scenario label (`rc1`), and the male and female
Autotest run directories before cleanup. It verifies the file hash in both
runs and counts each shape, skin instance, skin data and partition block
once. HEAD is included in the hidden totals. Shared nodes, materials, TRI
data, textures and resource caches are excluded from those totals.
These measurements describe file layout and culling flags. CPU skinning
time, resident memory, GPU submissions, FPS and headset visibility were
not measured.

## Reproduction

Use `plugins_016.py` and `package_016.py` in
`development/tools/release-builder/src`. The inputs are the original
0.15.0 archives, compiled records and scripts, and four Release DLLs.
Under the binaries directory place `CLAWDistribution.dll` in each of `SE`,
`VR` and `Contacts`. Provide `Reader/Release/CLAWStockFsmpMatrixReader.dll`
and the matching `Reader/BUILD.json`. Use Python with NumPy for the NIF
builder. The packer checks all 40 core selections and both VR selections.
It unpacks each result and compares every file with its staged SHA-256.

Run `python -B development/claw/test/python/integration/check_rc2_016.py --archives DIR`
from the repository root to compare the two archives and scenario definitions
with the [recorded RC2 checks](../../claw/test/resources/compatibility/rc2-016.json).
The packer's manifest describes the build before game testing. The test
record stores the subsequent measurements and exclusions separately.

Run `check_wrye_forms.py` on the extracted pair with the original packages
as positive warning controls. In the VR test components use
`sex_dispatch.scenario(label, sex)` and `sex_dispatch.analyze(folder, label, sex)`
on separate new games with the same installed profile. Both require the
same geometry provider and virtual controllers, with no diagnostic ESP.
Record the effective VFS providers, archive identities, save custody and
queue closure separately from the measured shape counts.
