# Shared projection for CLAW and Living Physique

[Projection.h](include/Projection.h) is the C++17 contract. It declares the
numeric types, a versioned interface (`morph_matrix::v1`) and synchronous
adapters for a caller's existing input, edge, target and result arrays.
[Projection.inl](src/Projection.inl) owns validation, transformations, both
reductions, output bounds and rounding. No engine, filesystem, heap or runtime
library is required by the evaluator. Native DLLs and freestanding WebAssembly
build their own copies.

## Binding channels

1. The consumer resolves names, units, availability and ranges. CLAW reads body
   morphs, NPC weight, face traits, height and coat channels. A colour is a set
   of channels with a separate availability signal. Living Physique supplies
   regional condition and a nutrition reserve. Signed values remain signed.
2. Feed stable numerical snapshots to `evaluate`. Accessors can be called more
   than once, particularly for compensated reduction. They must never query a
   changing actor or mutate the provider. Each caller owns its workspace.
3. The output callback writes only to a local result vector. All calculations
   and validation finish before publication. On failure discard the workspace.
   On success the consumer maps indices to names and applies its own ownership
   and freshness checks before writing morphs, selecting materials or updating
   a preview.

[MatrixKernel.h](include/MatrixKernel.h) and [MatrixKernel.cpp](src/MatrixKernel.cpp)
are the narrower CLAW adapter shared by Skyrim and the offline editor. The
28-byte C layout supports transforms 0–5. Living Physique uses the C++ interface
directly, including signed endpoint modes 6 and 7. The generic evaluator has
no product-specific list of actors, morphs, colours or gameplay properties.

### Adapter boundaries

| Source | Numeric snapshot | Application owner |
| --- | --- | --- |
| CLAW body | SKEE supplies effective morph values. NPC weight and human traits have explicit channels. TRI supplies shape deltas for a model. | CLAW verifies the actor and target model, writes only its own SKEE key and checks the result. |
| CLAW coat | Skin and hair components, availability and seed feed the coat rules. | The appearance system selects and restores materials under the existing ownership rules. |
| Living Physique | Regional condition and the signed nutrition reserve. Survival hunger affects the reserve through the local simulation. | Living Physique applies its morph results. Survival owns the hunger meter. |
| MorphBench | The editor supplies the selected profile and a local snapshot. | The editor updates the preview through the host SDK. |

CLAW's [channel adapters](../docs/core/matrix-contract.md#channel-adapters)
resolve names separately from numeric evaluation. Each consumer retains its
own rules for availability, units, signs and recipient freshness. The shared
C ABI includes [SourceBinding.inl](src/SourceBinding.inl) for native and
WebAssembly callers. Living Physique needs only the projection interface
and its implementation.

## Using the split interface in Living Physique

The existing Living Physique checkout at `01a7961daddef69731d2fe5b3c306beb949a5947`
still obtains the header-only implementation from CLAW
`c2ce5497ea70393e9a88ada5ba9fd72ea6802ebb`. Keep that source for historical
rebuilds. These are migration instructions for a future consumer change.

* Pin the public `include/Projection.h` only, with LF line endings. The v1
  SHA-256 is `2282d90131e6ab335154987b0ca6c432506af0eda9002361e9412014562b4fab`.
  Require `morph_matrix::interfaceVersion == 1` in the adapter. A newer
  implementation must compile against that header and pass the numeric tests.
  Record implementation and toolchain digests in the build receipt for reproducibility.
* Keep `include/Projection.h` and `src/Projection.inl` in sibling directories.
  The CMake interface target `morph-matrix-projection` supplies the public
  include path and floating-point options. The header includes the implementation
  so the compiler can instantiate typed accessors and evaluate scalar helpers
  at compile time. Existing `#include "Projection.h"` and `morph_matrix::evaluate(...)`
  calls work unchanged. Rebuild the consumer when the implementation changes.
  The versioned contract provides source compatibility. It does not support
  hot swapping binaries.

In the consumer, replace the old two-file resolver block after the core target
is declared. Set `CLAW_COMMON` to the selected `development/common part` path
and put the v1 digest above in the existing `projection.sha256` file.

```cmake
file(READ "${CMAKE_CURRENT_SOURCE_DIR}/development/src/main/dependencies/projection.sha256" MORPH_MATRIX_PROJECTION_HEADER_SHA256)
string(STRIP "${MORPH_MATRIX_PROJECTION_HEADER_SHA256}" MORPH_MATRIX_PROJECTION_HEADER_SHA256)
add_subdirectory("${CLAW_COMMON}/src" "${CMAKE_CURRENT_BINARY_DIR}/projection")
target_link_libraries(living-physique-core PRIVATE morph-matrix-projection)
```

* Update `development/src/main/python/projection.py` and
  `development/src/main/dependencies/projection-source.json` together. Check
  the approved header digest before using the source tree. Track the actual
  implementation and recipe digests in build records. The old
  `projection.cmake.sha256` check binds the prior layout and should remain
  specific to historical builds.
* In the Living Physique Morphbench build keep the native JSON, Core, Config,
  Workbench, public API and export checks. Pass `-I<common>/include` to
  Emscripten when compiling `Core.cpp`, `Config.cpp` and `Workbench.cpp`.
  Keep `-fno-fast-math -ffp-contract=off`. The compiler reads `Projection.inl`
  through the header. Include its digest in the rebuild cache key.
  Update the old two-file lock and cached source list in that consumer.
  No CLAW-specific C adapter, SKSE or Skyrim installation is needed.

Run [the portable checks](test/README.md), the consumer's CoreTests and its
Morphbench `offline.cjs` against the previous native CLI. Also try a wrong
header hash and a compatible implementation-only change. The first must fail
configuration, the second must preserve the observed outputs.
