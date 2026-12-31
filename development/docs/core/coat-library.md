# Coat selection and materials

The FOMOD installs three XML files under `SKSE/Plugins/CLAW/`.
`CoatMatrix.xml` produces a named numeric dictionary through the common evaluator.
The shipped candidate palette defines `SkinGroup` and `HairGroup` separately.
Skin RGB selects the body diffuse. Hair RGB selects the head, fur and optional
equipped VR ear diffuse. Both use separately installed Elegant textures with
their original colours. In 0.16.0 the saved reference seed selects the body
and mane independently within the eligible groups. Manual choices still
select one full coat. Updating the palette can change an existing automatic
choice once. The random seed and save record format are unchanged.
Mappings without the regional groups keep the previous combined-colour route.

Schema 1 remains supported. Its scalar intervals also remain the schema-2
fallback. Each includes its lower bound, and the final interval includes 1.
The current matrix uses the seed alone when neither colour is available.
Manual assignments take precedence. Several logical IDs can share a material.
`CoatLibrary.xml` describes ten externally installed material sets and their
texture paths, so integrations can retain prior logical identifiers.

### Configured colour groups

Schema 2 binds `red`, `green`, `blue` and `seed` attributes to exact-case matrix
output names, alongside the legacy scalar `output`. Each `Group` has an opaque
`id`, one or more normalized-sRGB `Anchor` entries and logical-ID `Variant`
entries. Members must exist, be non-alias choices and belong to only one group.
Regional groups use the same `Anchor` and `Variant` syntax as `Group`. Their
anchors describe captured human colours in normalized sRGB. They use the
matrix's `dye.body.*` and `dye.hair.*` RGB outputs independently. If only hair is
known, its choice supplies the whole coat. If the hair diffuse set is unavailable,
the skin choice supplies every surface. Eyes, mouth and claws keep their own
materials. If neither colour is known, the scalar seed selects the whole coat.

An optional `PairRestriction` applies to designated automatic coat materials.
Its `skinGroups` and `hairGroups` attributes list the eligible group IDs,
separated by spaces. `Pattern` children identify the restricted materials by
their logical IDs. Both genuine colour sources must match eligible groups.
Otherwise the chosen material is replaced by `bodyFallback` or
`hairFallback`. Hair-only actors use the hair fallback. The same guard applies
to the scalar choice for actors without colours. Manual choices and mappings
without a restriction retain their usual behaviour.

The shipped rule reserves Black and Valley Black for a `black` hair group
with `deep` or `dark` skin. It substitutes Valley Grey for restricted hair
selections and Timber Dark for restricted body or seed selections.

The 0.16.0 palette uses the same ten external material sets. Five skin
groups and four hair groups have a second choice. Across the 48 skin and
hair group pairs, 25 allow two combinations, 13 allow four and 10 keep
one. That gives 62 distinct body and mane pairs across the palette, up
from 43. These counts describe the selector with complete files. They
do not imply 62 distinct texture sets or equal visual differences.
If a chosen body set is incomplete, the actor keeps its installed material.
If only the separate mane set is incomplete, the complete body set supplies
the entire coat.

Run the native `claw-coat-mapping` test for 256 persistent identities per
skin and hair group pair. To test the exact optional textures, pass
`CoatLibrary.xml` and the root of an installed Randomized mod to
`claw-coat-library-tests.exe`. This reads the real DDS headers and masks
one file at a time in the test callback. It never changes the installation.

Missing/nonfinite/out-of-range required numeric outputs withhold automatic
selection. A valid manual ID still wins without automatic inputs. Configuration
load checks all bound names against the matrix output dictionary.
An optional `available` attribute binds a numeric output that must be 0 or 1.
At 1 the adapter uses the RGB channels, including for skin-only actors. At 0 it
uses the scalar output. Older schema-2 mappings without this attribute and
older custom matrices without the output continue to use their hair-present gate.

The adapter converts RGB to Oklab and minimizes
`lightnessWeight * deltaL² + chromaWeight * (deltaA² + deltaB²)` over configured
anchors. Weights default to 1, must be finite in [0,1024], and cannot both be zero.
Ties use declared group/anchor order. The selected group's declared variant
order partitions the normalized variation into equal half-open intervals, with
1 selecting the last variant.

The 0.11.0 candidate uses weights 1 and 128. This preserves neutral greys while
allowing skin lightness to affect the blended colour group.
The authored groups are dark neutral, warm brown, light warm, grey and white.
Their anchors are actual sampled diffuse means, recorded with original hashes in
[`elegant-randomized.palette.json`](../../claw/resources/appearance/elegant-randomized.palette.json).
Seven fur textures receive equal weight after alpha-weighted linear-RGB sampling;
this is neither UV-area weighting nor rendered colour under game lighting. This
source metadata is not installed and redistributes no pixels.

The historical 0.10.0 record-input regression uses Skyrim.esm `HousecarlRiften` 0A2C91, whose HCLF
points to `HairColor06Auburn` 0A0431, CNAM bytes `30 23 21 00` (RGB 48,35,33).
The selected record hashes are `6e7559e62fd30bb1b526c570615b9d93efea65b0d5cdd16e9ed7070ddd6f3c10`
and `4ddc5271ca123fb605d6a02fb7acbbc99aeaa543bd35dbf1c78a24def46ea107`.
The retained 13F run reports a rendered hair source and ValleyBlack. It used
schema 1 and did not capture the RGB triple. The 0.10.0 rule selects the
warm-brown family for this auburn record across all seeds. This palette has no
red-only coat. Within the warm family the seed can still choose a lighter or
darker variant than the closest anchor. Native source tests cover neutral greys
and equal-luminance warm/neutral inputs. An in-game comparison needs fresh hair
RGB, mapping revision and selected diffuse paths from the same run.

The later SE candidate run `20261113-102317-d73973` measured the same RGB
48,35,33 on the Runa human specimen and its pre-transform twin. The twin
automatically received Valley Brown, with 12 managed surfaces verified and no
manual override. The game exited with code 0 and the run restored the profile.
The candidate used a precursor DLL and mapping, and captured no image. This
establishes the measured RGB-to-material route for that run. The final-release
mapping and rendered appearance are separate checks. Result SHA-256
`64c10cd5480d2bd64fdbd75c8b32f7394e1833a5975671cc2734cfae32a11258`.

The optional artwork is installed from Elegant's own Randomized component.
The adapter keeps the installed model material when the selected resources
are unavailable. No texture image is included in CLAW. The [installer guide](../../claw/resources/publication/runtime/README.md)
covers the official Randomized FOMOD installation in MO2 or Vortex. CLAW's
authored `RandomElegantWerewolves_MS.json` is an empty JSON array at the Data
root and must win that file conflict. Model Swapper's documented array format
then registers zero substitutions for this file, retaining CLAW's morphable
meshes. The PlayerOnly-compatible package also installs the same morphable body
at Elegant's player model paths, with its player-prefixed base diffuse names.
This permits the ordinary PlayerOnly installation without requiring a separate
texture-only extraction. Actual route and provider acceptance are recorded in
the dated verification rather than inferred from these resource aliases.

Each selected material is validated as one complete set before any geometry is
rebound. Missing files, incomplete DDS payloads and invalid DDS metadata reject that
set and retain the installed base material in the shipped original-colour mode.
The coat status records `DDS missing or header/size mismatch`. The base Elegant
textures remain required because the retained NIF materials reference them.
Successful and failed asset validation are cached for the session. Restart after
repairing the installation, or explicitly reassign the logical coat through the
API to invalidate that material's validation cache.

Texture paths select the assets. Catalog `bytes` and `sha256` retain source
provenance; they do not restrict installed resolution or verify content at runtime.
The adapter reads the actual DDS header. For legacy DXT1/3/5 and typed DX10
BC1 through BC7 it verifies the complete declared mip payload. Other pixel
layouts are delegated to the engine, rather than rejected by a format allowlist.
Both single-mip and partial/full mip chains are valid. Metadata must describe
one 2D image, dimensions up to 16384 and no cube, volume or array. Each
engine-loaded diffuse must have a renderer resource view and report the expected
dimensions and a single array element.
Thus the same configured paths work with Elegant 2K, 4K or valid mixed
resolutions; no per-resolution catalog or saved-coat migration is necessary.
Known-format structural checks detect truncation; other layouts rely on the
engine decoder. Neither detects arbitrary same-length pixel corruption.
Artwork remains an external dependency.

Ordinary morph cleanup preserves the appearance lease and its same-model yield
to a later writer. Race, unload, model and explicit suppression transitions own
appearance restoration separately. An unrelated body recomposition therefore
retains a texture set assigned by another mod to the current model.

Earlier catalog and palette tools document the withdrawn release. See its
[historical contract](https://github.com/Vhodnoylogin/claw/blob/a7076f51333372a349239a4fe68285f50d089572/src/docs/coat-library.md)
for its original tool usage and observations. Install artwork through the
original author's normal mod-manager distribution.

### Reviewed original Elegant palette

The extended automatic palette uses the real original materials in the
34-pattern Elegant Replacer 2K 2.1 library. The standard FOMOD still works
with Elegant Randomized's ten sets. Its aliases cannot supply the additional
original colours, and the CLAW archive contains no DDS from either provider.

Prepare the original archive with `coat_library.py prepare`. Run the same
tool with `reviewed-profile --library <prepared folder> --inventory
<elegant-2k-2.1.inventory.json> --output <new folder>` to verify the original
files and generate a two-XML override. Enable both folders in MO2. The
two-XML override must win over CLAW and the original library. Keep the default
CLAW `CoatMatrix.xml` active. Disabling the override returns to the normal
Randomized configuration. The extended palette needs the CLAW native build
that supports `regionalSeed="reference"`.

The [authored palette](../../claw/resources/appearance/elegant-regional-palette.json)
sets the skin groups for the body and the hair groups for the head and fur.
Auburn uses Brown ALT on the head and Maned or Bean on the fur. The generated
composites reference those installed paths directly. No texture is copied into
the override. Black is eligible only when both the skin and hair groups qualify.
The palette marks Dust, Himalayan and Shepherd as ochre body textures and Ashen as a
cool mane with a pale chest. The generator turns the single tone incompatibility
into an `AvoidPair` rule for each affected skin group. Its `body` and `hair`
attributes list one or more logical IDs separated by spaces. A warm torso and a
cool mane can still be paired elsewhere in the palette, including the approved
Timber Sand and Ashen combination. Manual choices keep their usual precedence.

The reference seed gives equal overall odds to each eligible body and hair
variant for the reviewed groups. With Ashen selected, it draws from the body
variants compatible with Ashen. Other mane outcomes compensate the excluded
bodies. If the excluded body and mane fractions sum to more than one, the
selector keeps the full body group and omits the conflicting mane options if
alternatives exist. This keeps all four warm bodies and both Coal and Shepherd
manes for warm skin and black hair. If every mane in a custom group conflicts,
the draw uses only the compatible bodies.

`regionalSeed="reference"` draws from the existing saved 64-bit seed with
separate body and hair domains. Rejection sampling avoids modulo bias in the
individual draws. The original `variation` field still exposes the normalized
seed for diagnostics. This mode allows the same original donor to appear in
different regional groups. Within a group, each material has one entry.

### Original-colour review and earlier tint experiment

The default `CoatMatrix.xml` emits only texture-selection inputs. The discrete
review uses Elegant's original RGB and fur opacity. Skin selects the body
texture and hair selects the head and fur textures. Changes in texture colour
come from the selected Elegant artwork and the game's ordinary lighting.

The earlier experimental matrix supplied `dye.body.*` from skin RGB and
`dye.hair.*` from hair RGB. Its hair saturation uses the distance between the
strongest and weakest RGB channels. Hair luminance maps to a 0.86–1.0 opacity
multiplier for fur layers already using alpha blending. The head and fur
receive the hair tint, and the body receives the skin tint. Missing source
colours leave their regions unchanged. A manual coat assignment still chooses
the base texture set. The installed artwork and all non-diffuse maps remain
external.

That tint experiment uses private per-surface FaceGen RGB overlay materials. It
passes colour, saturation and fur opacity separately from texture selection.
The engine can replace a tint or material during appearance updates. CLAW
retains the existing ownership checks and yields when another writer claims it.
Verify the actual tint and alpha on the rendered model and after model refresh.

## Papyrus interface

The native `CLAWDistributionNative` Papyrus interface provides:

```text
String[] GetCoatPatterns()
Bool SetCoatPattern(Actor target, String patternId)
Bool ClearCoatPattern(Actor target)
String GetCoatPattern(Actor target)
String GetAppliedCoatPattern(Actor target)
String GetCoatPatternStatus(Actor target)
Bool RequestCoatSurfaceAudit(Actor target)
String GetCoatSurfaceAudit(Actor target)
String[] GetCoatSurfaceAuditChunks(Actor target)
```

Use a fully qualified ID returned by `GetCoatPatterns`, for example
`elegant-2k-2.1/timber`. Setting or clearing returns admission to the actor-pinned
game-thread queue; `true` does not mean the material has been applied. The first
getter returns the requested override, while `GetAppliedCoatPattern` returns the
last successfully bound pattern ID, or empty. Status explains pending, unavailable,
fallback or yielded application. If the coat configuration fails to load, CLAW
retains the installed material and reports the configuration error on evaluation.
These reads are cached diagnostics from CLAW, not independent renderer measurements.

### Explicit current-surface observations

`RequestCoatSurfaceAudit(actor)` requests a separate read-only main-task sample
of an already bound actor's current loaded third-person human or werewolf model.
It never refreshes or applies
materials. `true` means queued; an already pending request or unavailable bound
appearance entry returns `false`. Poll `GetCoatSurfaceAudit(actor)` promptly after
admission. It returns empty while pending, invalidated, unavailable or more than
2,000 milliseconds old. A new request immediately hides the previous sample.
An accepted body/coat request, a model/race/load notification, material unbind,
actual morph cleanup or application, unload, deletion or world reset invalidates
the sample. A routine refresh with the same human model and no appearance writes
keeps the pending request or sample until its normal completion or expiry. The VM
getter reads only plain retained data and a monotonic clock. The queued main task
checks the actor, Distribution runtime and world again before accessing the model
and materials.

The result is JSON schema 1. Its `sample` and `modelGeneration` are process-local
decimal-string tokens, not saved reference IDs or pointer addresses. The model
token refers to a retained, observed third-person root; a different observed root
or an unload starts a new token. `ageMs` reports elapsed time since the main-task
sample. This is a timestamped observation, not a guarantee that an unreported
external write cannot occur between sampling and reading. Request a fresh sample
after every test action and retain each result outside the game for comparison.

For consumers with a short-string transport, use `GetCoatSurfaceAuditChunks`.
It reads the same cache once and returns the JSON as at most 64 ordered ASCII
strings, each at most 1,024 bytes. Join all elements with no separator **before**
parsing JSON; an escape sequence may cross a chunk boundary. One array contains
one complete observation and one age value. An empty array means unavailable,
with the same pending/invalidation/two-second freshness rules as the full-string
getter. It neither starts a sample nor relaxes the audit's inventory limits.

`surfaces` contains every geometry encountered beneath that root, including
unnamed and duplicate-name geometries. `managed` is membership in CLAW's twelve
explicit material names, with the engine's name comparison; all other rows are
excluded by that application rule. The sampler fails closed rather than
publishing a partial inventory when it exceeds 512 scene objects, 64 geometries,
128 name bytes, 512 bytes per texture string or its 64-KiB JSON budget.

Each row reports these observations independently of catalog selection:

- `name`, actual material `materialType` and `feature` numeric engine enums.
- `geometryId` is an opaque process-local decimal string. It identifies the
  same object across consecutive completed public audits on the retained
  root, including a geometry whose name or material changes. A missing or
  replaced object breaks continuity. Older samples and the private diagnostic
  payload may omit this field.
- `diffusePath` from the current lighting material's texture set and
  `diffuseResource` from its currently bound diffuse texture's resource name.
  They are separate fields and can disagree; neither comes from the desired
  catalog path. Missing or unsupported fields are JSON `null`.
- The current `tint` RGB for FaceGenRGBTint/HairTint features, without palette
  rounding, clamping or substitution; other features report `null`. Nonfinite
  channels report `null`. `materialAlpha`, `propertyAlpha` and decimal-string
  `shaderFlags` are likewise sampled actual fields.
- `noTint`: -1 unavailable, 0 absent, 1 false boolean, 2 true boolean, 3 other
  extra-data type. `tracked` identifies a surviving CLAW surface lease.
  `ownProperty`, `ownMaterial`, `ownGuard`, `ownTextureSet` and `ownDiffuse`
  compare current identities with retained lease witnesses. `healthyLease`
  additionally checks the existing full lease/tint contract. These are
  comparisons, not claims to discover arbitrary external owners.

`leaseRootCurrent` compares the sampled root with CLAW's retained root for
application or cooperative yield.
When a schema-2 automatic colour decision has an applied pattern on that root
and the sample confirms ownership of all managed coat materials,
`coatDecision.pattern` identifies it and `coatDecision.variation` records the
normalized value actually used to choose the variant. Manual selections,
scalar fallback and missing applied patterns leave this object absent. The
variation can change within the same discrete variant. For the 0.11.0 matrix,
compare it with the normalized seed. To isolate skin or hair influence, hold
the seed and other colour fixed and compare the applied group and material
against an independently evaluated matrix.
Strings preserve source bytes: ordinary ASCII uses normal JSON escaping;
non-ASCII bytes use `\u00xx` escapes (`stringEncoding="bytes-u00xx"`). This avoids
inventing a Unicode decoding for engine paths. Compare names/paths as source
bytes when non-ASCII is present.

For excluded-shape checks, compare the observed name/path/resource/feature/tint/
alpha/flag fields in complete samples around a bounded action, accounting for
model-token changes and duplicate names. This instrumentation does not itself
declare an excluded shape unchanged. It does not inspect pixels, opaque renderer
state, every texture slot, first-person VR graphs or unknown animation state.
Source/native tests establish transport, bounds and freshness; actual sampler
execution, lease readback and rendered output still require game evidence.
