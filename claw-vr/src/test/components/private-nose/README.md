# Isolated stock CBPC nose receiver

Test helpers retained from the CLAW-only right-wand probe on Autotest
fa291f80bfe68cbd85aac370b21d9a229d9110f4. The helpers import the stock Autotest
control interface and the shared
[contact-profile fixtures](../../../../../claw/src/test/components/contact-profiles).
The launcher, exact staged binaries, local logs and virtual profile are
external runtime inputs. This directory does not install or launch Skyrim.

The [test scene](../../resources/inspection/vr-addon/collider-showcase/npc-private-right-nose-0140.json)
specifies the actor and receiver, controls and pass conditions. This trial
keeps a full ACK tied to the same controller command throughout calibration,
waypoint travel, holds and neutral restore. Observe Skyrim's measured wand
and scoped CBPC events independently. The exact private receiver must first
prove identity with the current actor's Head transform. The sweep retains
stationary left hand and HMD and uses virtual travel only.

An earlier run witnessed six callbacks with the attached receiver and zero
before attachment. The far, re-entry and post-detach live controls remain
open. The replacement ACK adapter is qualified offline against the archived
partial-response behavior, with changed owner/server/pose, expiry and
persistent partial-response refusal controls.
