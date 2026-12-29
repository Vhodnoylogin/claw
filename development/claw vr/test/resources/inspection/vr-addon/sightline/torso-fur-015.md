# Lower field of view in Beast Form

The female first-person model showed white fur and a translucent layer near
the lower edge of both eyes when looking straight ahead. The male model had
a clear view of the floor. The effect was visible with and without CBPC.

## In-game controls on 28 December 2026

Skyrim VR 1.4.15, right-handed VRIK, virtual Vive, Realm of Lorkhan,
Geometry 1.1.1, ordinary Beast Form. The female 3BA input of 0.25 on
`Breasts` produced 0.6183312535 on `CLAWTorsoBreastSize` in the successful
female trials. The first-person body has 21 shapes, of which 10 are
visible. The material trials used the prior base DLL without CBPC, the
same world models, TRI, camera setup and XP32 skeleton. Only the two
female weight endpoints and the legacy alias changed between those trials.

| Trial | Player and change | Lower matches looking ahead | Return |
| --- | --- | ---: | --- |
| 20261228-013354-1604ac | Female baseline | 796/1008 | Passed |
| 20261228-013841-b4031c | Male control | 1008/1008 | Passed |
| 20261228-040657-d77caf | Female with CBPC | 811/1008 | Passed |
| 20261228-041409-26a5ba | Male with CBPC | 1008/1008 | Passed |
| 20261228-043348-940799 | Female, zero alpha on ChestBlend | 869/1008 | Passed |
| 20261228-044632-dc4cd4 | Female, four exterior materials | 1008/1008 | Passed |
| 20261228-052022-b60cd3 | Female, two exterior materials | 989/1008 | Timed out |

The two-material diagnostic still showed strands near the floor.
Its count comes from the eight settled level images captured before
the failure. The lifecycle showed WSEnemyMeters opening 113.76 s after
the spell and Tutorial Menu at 160.19 s. The wait for Nord expired.
The exit grace period elapsed. Restoration, unchanged saves and queue
closure were verified separately. This trial cannot qualify the add-on.

The four-material result retains alpha 1 and removes only the reverse
faces of the near-camera torso cards. Both paws remain visible when
looking down. All 24 return inventories matched the original human.
The release builder reproduces the [same mesh](../../../../../src/components/vr-body/IMPLEMENTATION.md)
from the static core and requires matching compiled asset hashes.

## Packaged dev.3

The installed add-on and the static dev.1 core were checked against both
archive receipts and the prelaunch file observation. These two tests used
the standard VR DLL with CBPC and the SE motion reader absent.

| Trial | Player | VFS checks | Level, lower | Down, centre | Human inventory restored |
| --- | --- | ---: | ---: | ---: | ---: |
| 20261228-060155-fea160 | Female | 67 | 1008/1008 | 324/324 | 24/24 |
| 20261228-063457-4004d0 | Male | 66 | 1008/1008 | 324/324 | 24/24 |

Each scenario completed 237 steps. Each of the 66 beast inventories
contained ten visible parts, from 21 female or 22 male parts. The hands
were visible when looking down. The initial blank stereo pair was
discarded in each run. Both tests restored the 22 aliases and VRIK
settings, exited normally with code zero and left saves unchanged.

## Measurement limits

Use the [settled pair procedure](../../../../README.md#stock-cbpc-and-diagnostic-comparison)
with the male control at matching pitch. The eight level images cover
both eyes twice before the downward tilt and twice after returning to
level. Each uses 126 textured floor patches. A score counts matches
above or equal to 0.80. It cannot measure a percentage of blocked vision.
In the successful trials, the four images at 25 degrees down matched all
324 central patches. Hands may cover the lower region in this pose.
The measurements cover compositor mirrors on a virtual headset. Physical
comfort, different calibration and the left-handed setup remain untested.
