# CLAW — Customizable Lycanthrope Appearance and Weight

Version @VERSION@ for Skyrim Special Edition

The werewolf chest now belongs to the torso. Head visibility can change
independently of the chest. Skin tone
influences the body coat. Hair colour influences the head and fur.

## Installation

1. Install SKSE, RaceMenu, Address Library and a compatible XP32 skeleton for
   your game, together with the Microsoft Visual C++ x64 runtime.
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

The FOMOD has two independent switches. Both default to **Off**. The base
installation needs no physics solver. Enable abdomen sag for a male or female
werewolf player, breast sag for a female werewolf player, or both.

Both options require **Skyrim SE 1.7.104**, matching
SKSE and the official **Faster HDT-SMP 4.1.1**. Choose the FSMP build your
CPU supports (No AVX, AVX, AVX2 or AVX512). These options install the CLAW
reader for the player. Leave both off on other game versions.

The standard models stay in place. The reader selects the gravity models
at game startup only after it recognizes the solver and the installed
model and configuration files. If FSMP is missing, the ordinary model
remains available. Restart Skyrim after changing the solver. Always
replace an older installation completely to remove previous motion files.

This package includes no tail physics, CBPC integration or VR build.
Install Faster HDT-SMP separately and keep its original DLL. Replace the
whole CLAW installation when changing switches to avoid leftover XML files.

## Credits and source

Elegant Werewolf Replacer by Wolflady500, based on work by KaienHash.
Valley coat textures by LilyValley807, texture processing by XilaMonstrr.
XP32 Maximum Skeleton Special Extended by Groovtama. Mod development
assisted by Codex.

[CLAW project](https://github.com/Vhodnoylogin/claw) · Third-party notices
are in the NOTICES directory of this archive.
