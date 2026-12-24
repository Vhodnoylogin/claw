# CLAW provider and paired-preview requirements

Tags: вервольф, инструменты, api, прогон, vr

Authority: owner direction, 2026-12-06. Treat these as development requests
with observable acceptance criteria. Use product graph startup to discover them.

## Skyrim Autotest: controlled SE anatomy in ordinary locomotion

For `autotest-claw-se-anatomy-motion-observation`, provide an admitted TEST SE
scenario on the exact CLAW 0.12.5 RC1 inputs (core ZIP SHA-256
`f83339dd066b68ef0d6f833e3456e1109e1acc5288a544db575f239bda7f7103`). Retain
physical run identity, exact installed resource winners, provider identity,
the actor and live model generation, standing/walking/running state, and
monotonic same-update solver/writeback, parent-relative and WORLD bone evidence.
Observe ordinary Beast Form and human return and check that anatomical
motion does not persist after return. Compare cold no-FSMP, stock tail, and
separate active gravity/zero-gravity lanes. Match gait and morphology so CLAW
can verify larger downward motion for larger abdomens on both sexes and
larger female breasts, with attached fur. Report missing phase, registration
or model identity as unavailable. A global step counter, console acknowledgment,
or a pause-only WORLD sample cannot establish deforming live anatomy.

The archived December 5 provider run
`autotest-d428932-se-standard-timed-20261205-q1` reached ordinary movement,
closed normally and restored, with `testResult.outcome=incomplete` and
`globalProviderQualified=false`. It does not exercise this CLAW subject or
the requested motion evidence. Packet SHA-256
`04b443b718650b8022b062de9635809357aa176b91cf3ca94e41c6ecf70f71f7`.

## Skyrim Autotest: VR body identity and attributed controller contact

For `autotest-claw-vr-body-and-contact-observation`, return typed observations
for a pinned CLAW core/VR install. Read the rendered first-person player body
identity, live model generation, applied form-scoped morph/coat or equivalent
surface evidence, and loaded actor after avatar switching and ordinary
transformation. Compare the player's output with the matching human/wolf
references. Record bound assets and the applied states together.

Drive each virtual open hand into and away from a known collider and collect
continuous pose arrival, signed separation and actor-scoped provider contact
start, held state and end. Retain both actor/form and model generation, hand,
region, capsule ID and a shared stamp or bounded correlation window. Cover
left/right ears, muzzle, chest and tail with same-fixture near, far and repeat
controls. Verify registration for the live wolf and teardown on 3D replacement
or human return. Unsupported operations (`actor.collider-bank`,
`actor.cbpc-contact-window`, or lack of an input trajectory with arrival
readback) must surface as unavailable. Keep exact runtime/provider and
tool qualification apart from subject checks. Record normal exit and restoration.

The December 5 `autotest-d428932-vr-unattended-timed-20261205-q1` packet
confirms generic tracked hands and observed HIGGS grip/drop, with normal close,
restoration and `globalProviderQualified=false`. This does not observe CBPC
contacts or the CLAW player body. Packet SHA-256
`03240e5f0d11e8f9aaa7194caa6e6feeb1c9e1174e4dc5abcfae64b49e288211`.

### CLAW production contact boundary

Keep fitted contacts scoped to the active wolf and live graph. A neutral wire
showcase with global TEST VR CBPC settings cannot be included in a production
path. The proof of fit is distinct from registration. On ordinary transformation
and model replacement, observe the correct effective morph bank on the new
wolf graph, retire the prior bank on return/unload, preserve the human provider
settings and an unaffected same-base peer, and verify optional FSMP tail motion
alongside contact. Stock VR contact callbacks on a born-wolf fixture do not prove
this lifecycle. The provider's ability to attach and retire this state is a
prerequisite for the Autotest observations above.

The 2026-12-06 finite fit sweep on exact VR 0.5.0 candidate assets measured
1,500 capsule samples across male and female, three actor weights and targeted
ear, muzzle, chest and tail morphs. Neutral capsules excluded assigned support
in 1,098 samples, with maximum gap 18.808 game units. Current-vector refits
met the 0.00005 GU support containment tolerance. That tolerance says nothing
about excessive surface clearance, actual animation or registered contacts.
The independent capsule-surface sampling at full chest morph found a largest
per-node P95 of approximately 12 GU. Calibrate fitted surface coverage before
using those capsules for qualitative contact acceptance.

## Morphbench: paired add-on host correspondence

For `morphbench-claw-paired-preview-host`, identify the host release and SDK
contract that support an add-on loading independently pinned human and wolf
NIF/TRI in one session. Confirm that the preview host can accept two sets of
morph values from a single edit with independent asset identities, discard
stale responses after a newer edit, and export the resulting matrix document
without modifying either asset or losing unrelated fields. Provide an exact
host/SDK fixture or record which operation requires a host change. Preserve
isolated origins and scoped preview/export authority. This is a compatibility
and acceptance request for Morphbench; CLAW owns its matrix and editor.

Application 0.9.0 supports isolated preview handles and per-handle morph writes.
The add-on can wait for both updates and discard a failed or superseded pair.
For a shared render revision, expose an atomic host batch that validates both
handles and both finite morph batches before mutating either preview. Return
one render revision for the two resulting states. Verify that a closed handle
or an invalid second batch leaves both previous states intact. This request
does not prevent the current add-on from presenting two settled results.

## CLAW Morphbench add-on: synchronised models and coefficient editing

For `claw-morphbench-paired-matrix-editor`, show both models together. A human
slider must deform the human asset and drive the wolf through CLAW's pinned
evaluator and selected matrix. Edit a coefficient and see the recalculated
wolf immediately, retaining the human input. Reject invalid values, bind the
matrix to its declared family and asset inputs, and save and reopen edited
coefficients without losing other overrides. Replay the exported file against
the same source matrix and compare the output with the native CLAW evaluator.
An offline rendered preview establishes this editor behavior, while game
acceptance remains covered by CLAW's separate runtime obligations.
