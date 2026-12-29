# First-person werewolf resources

`build.py` is an offline, component-local composition entry point. It uses the
existing CLAW split/skin/bounds adapters; it does not install files, create an
ESP, change the world body or call the engine. The pinned inputs in
`current-010.json` are the FINAL archive/FOMOD runtime files, including their
material and BODYTRI aliases. The earlier raw authoring NIFs are not substitutes.
Both current runtime endpoints intentionally come from the same sex `_0` file.
The builder can also use the equivalent body family from a newer clean-source
core archive. It checks the archive against its actual `build-receipt.json`,
resolves the physics-off FOMOD choices again and verifies each delivered model
and TRI against the reviewed profile. A change in the DLL or documentation can
qualify through the same body bytes.
The build report and install manifest record the version from the supplied core
installer. The world-motion overlay report also records that core version.

The build splits the head and torso triangles and remaps all 30 male and
31 female TRI morphs. The ownership threshold remains 0.5. Every vertex
with a nonzero breast delta stays visible, including whole connected fur
and blend cards. This keeps some extra head-side triangles on the female
model. The only female breast target is `CLAWTorsoBreastSize`. The male
model has none. The build rejects a changed catalog. An independent native
reader verifies triangles, UVs, materials, packed weights, bind transforms,
shader ownership and TRI records after the split.

The existing Neck graft removes visible Head/Jaw/ear-descendant skin influence
using the original rest product and existing XP32 Neck. Foreign/P1/hand weights,
old binds, geometry, materials and unrelated blocks stay exact. The candidate's
actual serialized weights/binds are checked against the intended Neck reference
over every current TRI coefficient independently from 0 to 1 at all 160 finite
poses. The original normalized/raw error limits .005/.075, packed-sum limit
.0005 and P1-change limit .005 remain. The affine error boxes include a declared
binary64 pad of 1e-8. These samples cover synthetic poses only.
Only new-Neck sphere radii are enlarged and rounded outward to float32 against
the complete current TRI cube. Original bone spheres are preserved and are not
requalified by this step.

The output has six namespaced resources under
`Meshes/Actors/WerewolfBeast/CLAW/FirstPerson/{female,male}/`. Each NIF points to
its same-sex namespaced `Body.tri`. The BODYTRI patch changes only its shared
string-table value. All blocks and IDs remain exact at this step. A remapped first-person TRI
therefore cannot replace the world body's original TRI. No external textures,
skeleton, third-party mesh or animation are copied into this payload.

## Torso fur in the 0.15.0 development overlay

After the BODYTRI rewrite, the builder clears the double-sided bit of
`ChestBlend`, `fur_chest`, `fur_belly` and `fur_back` for the female
first-person mesh derived from the 0.15.0-dev.1 static core. Each card
must be visible and own its lighting shader exclusively. The builder
compares the native flags with the serialized SSE block before editing it.
Restoring those four bits must reproduce the complete dev.2 NIF hash.
Both weight endpoints and the female legacy alias use the same bytes.
The old 0.14.0 pairing still uses its original NIF and matching DLL.

Rebuild both VR runtimes and regenerate contact tables when these pins
change. The model identity includes the source hash even when all fitted
regions and receiver coordinates are identical. The packagers check the
embedded NIF and TRI hashes before accepting a DLL.

## Reproducing the historical input

```text
python src/components/vr-body/build.py --body-root <final-runtime-bodies>
  --runtime-receipt <pinned-runtime-inputs.json> --skeleton <pinned-XP32-nif>
  --pynifly <explicit-addon-root> --morphbench <explicit-frozen-tool-root>
  --reference-mod <installed-Werewolf-Body-for-VR-source> --out <new-external-dir>
```

For a current core candidate, add `--core-archive <core-ZIP>` and point
`--runtime-receipt` to that archive's `build-receipt.json`. Supply the six
resolved physics-off files in `--body-root`. The historical recipe above keeps
its original archive and receipt pins.

The actual installed reference's NIF and saved author metadata are hash-pinned
as source proof for `1stperson_werewolf_hands.nif`. None of that mesh is reused.
`install-manifest.json` lists only the namespaced six files and declares four
disabled, fixed-sex/endpoint mappings to that reference path for a later probe.
It does not emit the alias, enable an install choice or claim native dispatch.
The actual VR sex/weight/path branch remains unresolved. First-person coat
leases, model reload/morph coherence, VRIK arm resolution, camera/Neck clearance,
headset hand/contact behavior and save/load remain explicit runtime gates.

Tests are in `test/components/vr-body/test_component.py`. Run dependency-free
checks through unittest discovery. Set `CLAW_VR_COMPONENT_ROOT` to a completed
candidate plus `CLAW_VR_COMPONENT_PYNIFLY` and `CLAW_VR_COMPONENT_MORPHBENCH` to
include actual NIF/TRI checks. They verify all four endpoints, all current morphs,
the protected support, namespace and exact source split, and reject hiding a
retained torso. No test starts a manager or game.

The retained October builders/resources remain historical references. This
bounded step reuses their functions directly rather than copying shared math,
rewriting their strict old profiles or silently applying their resource hashes
to a newer body family. It introduces no gameplay hook or second morph cache.
