# CLAW 0.16.0 RC1 compatibility

Tested on Skyrim SE 1.7.104 and Skyrim VR 1.4.15 using Autotest 0.9.0,
Bridge 2.7.0 and the shared queue. VR used virtual controllers. The
[run inventory](../../claw/test/resources/compatibility/rc1-016.json)
identifies both archives, installer choices, active plugins, winning files
and the reason for every exclusion. Run `check_candidate_016.py --archives DIR`
in `development/claw/test/python/integration` to check the hashes and scenario
identities. The [installation notes](candidate-0.16.0.md) cover migration limits.

The main series had 31 requests. Eight SE and 15 VR sessions yielded
measurements across 2,364 steps. These include conflicts and diagnostic
controls. Each measured session exited normally. All requests closed with
restoration verified and saves unchanged. Eight requests were excluded.
One SE session crashed during exit (0xC0000005). Two subsequent sessions
closed normally. The cause of the crash remains unknown.

## Player guidance

| Mod | Observed result | Recommendation |
| --- | --- | --- |
| Growl 3.7.2 | In both games, selecting Werewolf retained the CLAW coat and the character returned to human form. SE recorded 49 physics observations. VR retained the 1.10 body scale. | Load Growl before CLAW. Werebear support was outside the test. |
| Moonlight Tales Mini 1.25 | Its default appearance 16 equipped its own body. CLAW could not find the expected shapes in SE. VR had zero matching inventories across five samples. | Avoid combining the default appearance with CLAW. A separate control setting the appearance global to zero recovered the CLAW body in both games. The ring menu route is unverified. A compatibility option could leave body selection to CLAW. |
| OBody NG 5.2.2 | SE assigned two different HIMBO presets to an eligible wild NPC in separate games. All seven RaceMenu reads per game matched. In VR the provider was waiting in the initial world. After reload a human NPC received CBBE Strong. | Use the built-in host. VR assignment to wild werewolves remains unconfirmed. |
| Earn Your Shape 0.4.0 | The current human arm morph changed from zero to 0.008810 and 0.035469 and returned to zero after rollback. Beast biceps and triceps followed the latest value in both games. | The existing game interfaces suffice for this case. SE used 3BA, VR used the CBBE configuration. |
| OStim Standalone 7.5.2a and VR 7.5.2a-2 | No overlapping file destinations or plugin records with either 0.15.0 or RC1. The separate startup check ended before transformation. | Ordinary coexistence is plausible. Full runtime behavior, scenes and third-party body swaps remain unverified. |

Growl and Moonlight Tales Mini were installed and loaded separately before
`CLAW.esp`, followed by `CLAW - VR Body.esp` in VR. OBody loaded after the
CLAW plugins. The two CLAW archives each contain one ESP. Wrye Bash 315 read
Form 44 for the headers and armor addon 000CDD87. All four old ESPs triggered
the control warning. The 40 core and two VR installer projections are
offline coverage. The inventory identifies the selections actually installed.

## VR measurements

- One installation selected 22 male and 21 female shapes at five samples per
  character. With controllers lowered, both wrist nodes stayed about 3.5 game
  units above the corresponding controller nodes in standing and crouched
  poses. This measures tracking. Fingertip contact and the view with a large
  female chest in a physical headset still require inspection.
- Both cycles restored human VRIK 0.8.8 settings. Separate in-process loads of
  disposable human and beast saves retained the corresponding geometry, hand
  positions and settings. The beast coat also matched before and after load.
- The CBPC 1.7.3 observer recorded 429, 0, 908 and 0 callbacks across two
  beast and human cycles. Overlapping reads covered each recorded sequence.
  Near and far chest controls yielded 0/4/0/3/0 and 0/3/0/3/0. One callback
  does not necessarily represent one distinct physical collision.
- HIGGS 1.10.10 and PLANCK 0.8.3 registered a grip on the NPC head in three
  consecutive samples and then a release. During movement the head moved
  9.03 units along Y, the pelvis moved −0.02 and the controller moved 13.75.

## OStim evidence boundary

[The archive check](../../claw/test/resources/compatibility/ostim-files-016.json)
covers the union of all FOMOD destinations, including renames and folders.
OStim has 8,933 distinct destinations. The two CLAW packages together have
69 for 0.15.0 and 68 for RC1. Neither set intersects OStim. The male NIF
retains a hidden shape named `genitals`. The four body TRI files per version
contain no `CLAWCrotch*` controls. CLAW supplies no dedicated scene support.

To reproduce, run `ostim_files_016.py` with Python 3.11+, NumPy and 7-Zip.
Pass the Standalone ZIP to `--standalone`, the VR overlay archive to `--vr`,
the two CLAW archive directories to `--published` and `--rc1` and a scratch
directory to `--work`. The checker validates the six archive hashes first.

[One additional startup](../../claw/test/resources/compatibility/ostim-startup-016.json)
was excluded from the main series. The game returned the expected quest
at FE000801. An incorrect assertion expected FE001801. The session ended
normally after 13 completed steps. The corrected scenario in `ostim_016.py`
has only offline tests. OCreatures was absent. No adult add-on is included.
