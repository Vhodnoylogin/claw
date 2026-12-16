# Private FSMP breast writeback experiment

Stock Faster HDT-SMP 4.1.1 writes a simulated WORLD transform while the
animated hierarchy can later recompose WORLD from its unchanged LOCAL
transform. The retained SE FrameSync trace joined the stock writer to a
later game-task observation on the same actor. The ordinary animation
returned the two Breast P1 nodes to their original relative poses.

`stage_provider.py` applies a scoped experiment to a separate, pinned,
GPL-licensed [FSMP 4.1.1 source copy](https://github.com/DaymareOn/hdtSMP64/releases/tag/v4.1.1).
It verifies the three original source hashes before changing them. Build the
result with the provider's normal SE build instructions. The change is active
only for the CLAW female XML path and the exact pairs of breast drivers and
PreBreast parents. It retains the existing solver and writes its parent-relative
result to LOCAL when the prior LOCAL matches the unchanged reference or the
last published pose. Reset, kinematic conversion and destruction restore only
the retained pose that this system still owns. The experiment does not qualify
sleep, distant actor transitions, provider reloads, other physics mods or VR.

Keep the compiled provider, SDK dependencies, raw logs and all game assets
outside CLAW Git. Test only in the disposable SE profile. The provider is a
test input and is not included in a CLAW archive. Two XMLs use the same build
and same NIF/TRI with gravity factors 0 and 1 to isolate simulated gravity.
The ordinary movement scene keeps live joint transforms and poses the same
pinned Morphbench geometry with the observed bone contribution. Keyboard
receipts alone do not establish movement. The readback checks actual player
travel, per-sample speed, actor continuity and the two SKEE morph values.

On Skyrim SE 1.7.104 the selected 29 November trials used the same female
player at weight 75, the +75% forward profile, its fitted fur and the same
writeback build. Gravity run `20261129-170156-0b5ab9` and zero-gravity
run `20261129-170338-6fe8d8` both exited normally and restored their
test profiles. Matching 32 small and 25 large movement samples by their
animated anchor pose gave P1-weighted `head` P90 downward components of
0.413 and 0.674 game units. The observed movement peaked around 121
game units per second. The full-speed pair retained the local writeback
but did not meet the minimum size difference. The replay does not measure
rendered pixels, stock-provider support or VR.
