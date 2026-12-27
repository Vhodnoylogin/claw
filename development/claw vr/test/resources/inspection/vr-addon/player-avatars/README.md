# Playable CLAW VR avatar comparison

For indexed matrices, keep all referenced XML files in `matrices/` beside the selected `MorphLinks.xml`. The inspection fingerprint covers them together.

The scene selects three profiles of the actual playable character. All three
use a male Nord at weight 75 with the same HIMBO setup. The light slot uses
blond hair and a neutral build. Athletic uses warm skin, auburn hair and larger
shoulders, arms and thighs. Dark uses darker skin, black hair and an intermediate
build. The hair colors and skin tones come from the installed Skyrim master.

Use the male CLAW VR body selection, the original CLAW core, VRIK and the exact
HIMBO test body. The profile also needs SKSEVR, RaceMenu VR with the matching
SKEE provider, DevBench, World Observer and the CLAW topology witness. Select
the Nord male preset 1 in the cloned TEST VR profile and enter the owned QASmoke
station through [test_room.py](../test_room.py). Voice and other launch tooling
remain external to the add-on.

Before launch, run `validate_roster.py` on the installed VR `Skyrim.esm`, winning
HIMBO `MorphLinks.xml`, human `malebody.tri` and local PyNifly root. The script
verifies the stock skin/hair forms, the released matrix coefficients and populated
human slider deltas. This is an input check.

The launcher can call `run(session, ('light', 'athletic', 'dark'))` for a bounded
automated sequence. An assisted launcher keeps one `AvatarScene(session)` and
passes the operator's named command to `scene.execute`.

```json
{"schemaVersion":1,"action":"select","requestId":"review-001","slot":"light"}
```

The supported slots are `light`, `athletic` and `dark`. `status` and `finish`
omit `slot`. A selection returns the owned playable actor to human form through
the vanilla timer if needed, applies the roster's exact tint and keyed morph
values, checks the rendered human materials, then casts Beast Form. It reports
actual CLAW/SKEE wolf coefficients and native topology. `finish` ends command
ownership. The launcher is responsible for clean game/profile teardown.

After the vanilla startup effects retire, the scene waits for the automatic
coat and checks its selection against the actual live material audit. The
receipt keeps the initial and settled observations. Any loss of the lease
remains visible as a failed check.

Keep the native JSON receipt and compare the bodies in an actual headset. The
topology and material observations do not establish what reached the headset.
This scene never writes a save over a user character or drives outside its
owned copied profile.

### Owner headset review

The 29 November virtual-device run `20261129-171121-88e3d1` selected all
three slots on the same player, then restored the disposable profile. The
live human materials and all 12 wolf coefficient assertions matched. The
automatic torso selections were Timber, Brown and Timber Dark. Each slot
retained twelve healthy managed material bindings. World-body topology was
read back separately from first-person headset visibility.

The 14 December runs `20261214-171141-91d1cf` (Elegant 2K) and
`20261214-175027-e6609b` (Elegant 4K) passed all three slots with the current
CLAW core. Both runs produced identical human inputs, wolf coefficients and
selected coat palettes. The material audit confirmed the winning diffuse
resources for the separately installed texture variant. Both runs returned
to human form, exited with code 0 and restored their disposable profiles.
The 4K verification consumed the executor's complete checked VFS batches
through its public proof validator.

For a physical headset, use the dedicated TEST VR review profile and
complete Skyrim VR's ordinary player setup as Nord male preset 1 at
weight 75. Launch SKSE manually. Use
[`manual_review.py`](../manual_review.py) with the machine-local profile
manifest, the pinned executor and the actual owner start reference.
The review binding reads the active MO2 profile, VFS winners, process and
world identity. The local manifest pins the same mapped-module witness used by
the virtual-device run so the review checks the actual MO2 backing files for
the loaded DLLs. Begin with the gameplay HUD visible and all menus closed.
The review keeps the owner's existing SteamVR configuration and
leaves the owner's game open when the review finishes.

[`owner_session.py`](../owner_session.py) accepts `select --slot light`,
`select --slot athletic`, `select --slot dark`, `status` and `finish`
for the exact live review directory. An active Codex turn can poll the
configured headset speech operator, choose one named action and verify the
reply before confirming it through the headset output. Actual audio and
visual headset acceptance require the owner's physical session.
