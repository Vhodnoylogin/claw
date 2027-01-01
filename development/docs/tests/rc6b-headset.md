# RC6b physical headset, 2027-01-02 (local)

OpenComposite, Redguard female, CBPC choice. Both attacks worked. Grip and
trigger curled human fingers on both hands but only the right wolf paw.

Run development/claw/src/python/vr/prepare_ik_aliases.py with --fingers-only,
--skeleton, --skeleton-sha256 and one --body per installed RC6b body (four
weight endpoints plus first-person hands), with a new --out-dir.

- Input skeleton SHA-256 8b0b8ee60ffee2b8430dc8e4d15c4ab7057c832f53b84e06ce4b71ddf0982dbf
- Probe SHA-256 356db164c10b90e4064c3721d5ad369f1319b46b50245ef8a43da626a55b5161
- Fifteen header bytes changed. Human-first lookup went from zero weighted
  left finger subtrees to fifteen. Arm selection was unchanged. This models
  lookup only. Compare left and right joint rotations and visible curl with
  separate trigger and grip holds before adopting the change.

The user reported intermittent loss of the legs and fur crossing the view.
In four steady samples the third-person pelvis was about 67 game units
behind the camera along actor heading. First-person anchors were ahead.
Sequential node queries cannot identify the rendered surface. Compare the
actual skin matrices of the visible body during pitch changes before moving
the camera. Crouch height direction was correct.

The scripted human tint reverted from -12179943 to -3755864 after returning
to human form. The second wolf retained TimberDark. Repeat with a skin tone
committed inside character creation before attributing the reset to CLAW.
Do not overwrite the player's human tint from a cached coat.
