# CLAW 0.14.0

## Optional werewolf gravity for Skyrim Special Edition

Install **CLAW-0.14.0-SE.7z** with your mod manager. Replace the previous
CLAW installation completely, including when changing FOMOD options.

In **Werewolf motion**, choose either effect, both, or neither.

- **Abdomen motion** adds gravity to the player's male or female werewolf abdomen.
- **Breast motion** adds gravity to the player's female werewolf chest.

Both options default to off. You can keep the normal body without installing
a physics provider. The new options require **Skyrim SE 1.7.104** and
a separate [Faster HDT-SMP 4.1.1](https://www.nexusmods.com/skyrimspecialedition/mods/57339)
installation. This release leaves out the previous tail effect, CBPC and VR.

The chest now belongs to the torso, so hiding the head can leave the chest
visible. Body and coat rules load from XML files in `matrices/`. Keep the
index files and their referenced fragments together when customizing them.

### Setup

Install the matching SKSE, RaceMenu, Address Library, XP32 skeleton and
Visual C++ x64 runtime. For individual coats, choose **Randomized** in the
[Elegant Player Only FOMOD 4K or 2K](https://www.nexusmods.com/skyrimspecialedition/mods/93336?tab=files).
Keep its textures enabled and let CLAW win model conflicts. Select the actual
male and female bodies in the CLAW installer. Build BodySlide bodies with
**Build Morphs** enabled.

### Tested configuration

Player transformations were checked on SE 1.7.104 with SKSE 2.3.1,
3BA and HIMBO, with FSMP 4.1.1 No AVX and without the provider.
[Testing scope and exclusions](https://github.com/Vhodnoylogin/claw/blob/claw%2F0.14.0/development/docs/tests/release-0.14.0-2026-12-27.md)
· [Modder guide](https://github.com/Vhodnoylogin/claw/blob/claw%2F0.14.0/development/docs/core/modder-guide.md)

Only the **7z** is installable. The JSON records the build before game tests.
The guide and checksums are for reference.
