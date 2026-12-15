# CLAW — Customizable Lycanthrope Appearance and Weight

Version @VERSION@

The werewolf chest now belongs to the torso. Head visibility can change
independently of the chest, including in the separate VR add-on. Skin tone
influences the body coat. Hair colour influences the head and fur.

## Installation

1. Install SKSE, RaceMenu, Address Library and a compatible XP32 skeleton for
   your game, together with the Microsoft Visual C++ x64 runtime. For Skyrim
   VR use the VR versions and enable Skyrim VR ESL Support.
2. Install **Elegant Werewolf Player Only FOMOD 4K** or **2K** from
   [Elegant Werewolf Replacer](https://www.nexusmods.com/skyrimspecialedition/mods/93336?tab=files).
   Choose **Randomized** to enable individual coats. Without the optional
   coat textures CLAW uses the installed base coat. Keep Elegant enabled.
3. Install CLAW through the FOMOD and let its meshes overwrite Elegant.
   Choose HIMBO or Vanilla for male bodies and CBBE, CBBE 3BA, BHUNP 3.34
   Advanced Ver4, UNP Renewal 4.6 or Vanilla for female bodies. Match the
   installed body. Build morph-based bodies in BodySlide with **Build Morphs**
   enabled. Vanilla and classic UNP use actor weight.
4. Replace your previous CLAW installation completely when updating or
   changing motion options. Existing actors keep their saved matrices.
   A new game starts with the selected defaults.

**Use OBody presets for wild werewolves** requires OBody and its dependencies.
Leave this option unchecked to use the available parameters for those actors.

## Optional motion

All three switches default to Off. Install Faster HDT-SMP separately if you
enable motion. Tail motion uses the FSMP build for your game.

Abdomen and female breast gravity require **Skyrim SE 1.7.104**, matching
SKSE and the official **Faster HDT-SMP 4.1.1**. Choose the FSMP build your
CPU supports (No AVX, AVX, AVX2 or AVX512). These options install the CLAW
reader for the player. Leave both off on other game versions.

For a first-person VR body install the matching **CLAW - VR Werewolf Body**
add-on and VRIK. The add-on keeps the player's body free of FSMP. The core
tail option controls NPC werewolves.

## Credits and source

Elegant Werewolf Replacer by Wolflady500, based on work by KaienHash.
Valley coat textures by LilyValley807, texture processing by XilaMonstrr.
XP32 Maximum Skeleton Special Extended by Groovtama. Mod development
assisted by Codex.

[CLAW project](https://github.com/Vhodnoylogin/claw) · Third-party notices
are in the NOTICES directory of this archive.
