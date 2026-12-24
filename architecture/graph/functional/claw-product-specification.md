# CLAW product specification and verification plan

Tags: claw, morphbench, physics, testing, formal-verification

This specification records the owner's CLAW goal and subsequent decisions as a proposed set of observable axioms. The dated instructions and the [CLAW journal](../../chats/claw/report.md) retain their authority. Proposed coverage or quantitative acceptance thresholds do not change the product promise. See the [evidence ledger](claw-product-evidence.md) for the checked artifacts and remaining work. This update does not resume implementation or authorize a launch.

The [asset and colour compatibility proposal](claw-asset-and-colour-compatibility.md) describes where external models, TRI, textures, and coat providers can compose with these contracts.

## Domain and assumptions

An actor instance is scoped to a save and mapped through its persisted reference identity. A transformation epoch starts from a witnessed human state and ends on human return. An observation carries the game edition and build, installed family, matrix and asset identities, provider and options, actor, epoch, view or pose, and phase. Unknown input and an observed zero are distinct. A born werewolf has no human snapshot and follows its separate configured default or wild OBody route.

Use `h` for the supported human input vector, `f` for the resolved body family, `M` for the effective matrix revision, `s` for the stable seed, and `W` for the wolf output. Separate appearance state, rendering, simulation and contact. A source pin or a successful check in one context supplies evidence for the named case.

## claw-identity-projection

**A1. Projection and lifecycle.** For a supported human-origin actor with identical valid inputs, `W = M_f(h)` yields identical target coefficients within the declared numerical tolerance. Supported body and face inputs, weight and proportions affect the declared body, head and other active target channels. Values missing from a source retain their declared fallback. Wolf writes belong to the current epoch. Human return restores the human form and preserves human-owned morph state. Save/load or refreshed 3D restores eligible state for the same actor. Intentional rebind or migration may change the effective revision according to its documented policy.

### claw-projection-contract

Compare source and target coefficients by actor, matrix, ownership and phase. Prove or measure only declared channels. Keep body, colour, and rendering outcomes separately observable, including failure to apply a material after a successful morph write.

### claw-projection-lifecycle-check

Cover player and NPC, an unchanged and changed source, a nonzero supported face vector, two transformations, save/load, ordinary return, retained snapshots after upgrade, and a deliberate rebind. Keep arbitrary unsupported beast-race inputs and numerical parity separate from visible geometry.

## claw-body-family

**A2. Family ownership.** Installation selects one default per applicable sex. Valid explicit NPC compatibility and previously stored assignments follow the documented precedence; each adopted actor uses one effective family matrix. HIMBO, CBBE, 3BA and BHUNP use their declared inputs. Classic UNP and Vanilla use weight as their body input and may also use available common traits. An unsupported or ambiguous private asset carries no interoperability promise.

### claw-family-contract

Resolve explicit bindings by the declared naked skin/body route and scoped identity. Multiple disagreeing eligible bindings withhold adoption. The standard install uses the configured default when no matching override exists. Outfit paths and shared filenames alone do not identify a body family.

### claw-family-coverage-check

Compare actual winning NIF/TRI resources and the selected matrices across applicable families and both sexes. Include Khajiit, Argonian and mixed default/explicit BHUNP controls. Verify file- and game-level behavior of the separate optional NPC compatibility archive before offering it in Miscellaneous.

## claw-regional-coat

**A3. Coat identity, consistency and fallback.** Available skin selects the body group, available hair the head and fur group. The actor seed selects reproducibly within the eligible pool with fixed inputs and policy. Each eligible texture has equal selection probability under the agreed random-word model. A permitted manual selection takes precedence. Missing inputs or assets follow the documented fallback. Preserve authored Elegant colour values in the reviewed profile. Treat pair restrictions as constraints on eligible combinations.

### claw-palette-contract

Identify export and runtime selection by actual XML and asset bytes. Separate colour classification, joint material selection, provider availability and visual approval. Uniformity within eligible pools concerns a specified probability space. A deterministic map from a finite equally weighted set can have equal bucket counts only if its cardinality is divisible by the number of buckets.

### claw-coat-package-check

Identify the default one-variant XML and the separately generated multi-variant profile independently. Read back the installed policy and selected DDS from the intended installation paths. Retest eligible group membership, stable seeds across save/load, manual precedence, missing-resource and hair/skin-unavailable fallbacks, and joint constraints. Review revised pairs under comparable light using the saved scenes. Determine explicit policy for a fully forbidden group before claiming arbitrary palette support.

### claw-coat-distribution-check

For a forbidden body × mane rectangle, equal per-option marginals are feasible only when the total excluded-side shares add to at most 1. Verify the constructive compatibility model and a deliberately infeasible example. Review correspondence with `CoatMapping.h`. Test empirical frequencies over supplied actor identities separately from the accepted-word rejection calculation. Record the release profile and report budget/tolerance before interpreting a statistical check.

Related models are `claw-coat-compatible-marginals` and `claw-coat-three-bucket-words` in `knowledge/formal/`.

## claw-se-anatomy-and-motion

**A4. Anatomy and optional motion.** Chest-cage width, forward breast projection, and abdomen fullness are distinct. Muscular expansion follows the human ribcage on both sexes. Fullness is localized below the chest. The selected tail and abdomen features are independently opt-in, and a supported static install animates correctly without FSMP. Current VR motion scope is tail only. Requested optional SE breast motion, fur attachment and simplified SE contacts require separate acceptance. Ear motion remains outside the current SE and VR release scope.

### claw-se-motion-contract

Treat topology, NIF ancestry, live bone attachment, registration, parent-relative writeback during ordinary motion, deformed surface, and visual acceptance as distinct observations. Optional motion must be attributable to the selected rig and provider. Use cold-off or independently clean controls when disabling the solver can retain the last local transform. Hold pose, load and effective actor geometry fixed for comparison. Establish user-visible salience separately from CPU cost.

### claw-se-motion-check

For 0.12.1, replay clean off/on pairs in walking and running for both sexes with pinned providers, check neutral no-provider geometry and independent toggles, then inspect skin/fur and compare CPU load using the same scenario. Tail can use stock FSMP. The verified R1 abdomen path uses a separate SE 1.7.104 provider. Coordinate provider availability and reassess release scope before claiming other runtimes or advertising stock support. Check optional breast movement, fur anchoring and SE contact in separate obligations within this workstream.

## claw-vr-extension

**A5. VR extension.** VR Body requires the core and VRIK for the intended first-person route, and uses the same actor-specific morph and coat semantics. Optional FSMP provides tail motion. Optional contact integration covers body, muzzle, chest, ears and tail with bounds fitted to posed and morphed geometry. Record what happens with HIGGS and CBPC absent or present, with provider requirements applied only to the affected capability.

### claw-vr-contract

The add-on must compose with pinned core assets. A display or world-avatar record cannot alone establish headset view. Collider fit/refit, live hand-to-region contact and physical response have distinct checks. Test both positive and negative contacts by actor, handedness, region, epoch and morph setting. Distinguish internal CBPC overlap from interaction or force provided by HIGGS/PLANCK.

### claw-vr-view-check

Exercise the current 0.5.0 candidate with HIMBO and 3BA, exact deployment, ordinary transform/return, morph and coat parity in the observed first-person path, and player/human/wolf mirror scene. Confirm optional tail movement and headset visuals.

### claw-vr-contact-check

Use a reproducible stationary-wolf scene with a visible debug overlay. Record same-frame collider bounds, hand position and events for target regions at multiple TRI settings, with no-contact controls. Verify supported dependency combinations and absence behavior. Require intended changes in contact or motion for the mechanism actually advertised.

## claw-adult-extension

**A6. Optional anatomy.** The adult component is a separate opt-in add-on to the compatible core. Preserve the unrelated core routes when it is absent or left at its default. Appearance, optional motion and contacts are independently accepted on the supported revision. A test package or an offline mesh composition qualifies only its stated scope.

### claw-adult-contract

Pin compatible male assets and the core. Require disjoint dynamic bone ownership for composed rigs with explicitly shared compatible anchors. Keep unrelated meshes, matrices and materials intact.

### claw-adult-release-check

Rebase the separate package to the chosen core and verify both endpoints, visibility, transformation/return, selective motion and optional collision with an actual matched peer. Retain the original failed motion case as a negative reference.

## claw-evidence-scope

**A7. Scoped evidence and continuous tooling.** Acceptance is a property of a named obligation and applicable evidence at pinned inputs. Proofs establish modeled consequences. Historical and current game observations carry their own scope. Visual acceptance covers what a player can judge. Morphbench is a test/build capability, Autotest and DevBench are testing capabilities, and MO2 API Bridge supports the test environment. Preserve field observations and provenance so the owning tool chat can act on them. The complete morphology range and aesthetic review follows functional acceptance, except for the specific early colour and shape work the owner requested.

### claw-evidence-contract

Record build and assets, environment, state, observed values, controls and decision. Keep screenshots and raw runs outside the journal where appropriate, and keep reusable CLAW scenes in the product repository. Preserve the [archived mass correspondence](claw-morphbench-correspondence.md) as a distinct bounded case. Tool implementation and release decisions remain with each tool owner.

### claw-tool-conformance-check

For Morphbench, tie exact export and preview operations to sampled provider values and rendered or projected geometry in matched CLAW cases. Cover selected FSMP, collider and matrix operations. The Autotest chat owns the independent Morphbench 0.9.0 package recheck. Apply its result only to its version, capabilities and inputs.

### claw-final-quality-check

Once functional gates are accepted, use paired scenes for range limits, combined morphs, silhouette and self-intersections in motion. Review overall human-to-wolf aesthetic mapping with the owner. No launch is implied by a pending obligation.
