#pragma once
#include "claw/Morphs.h"
#include "MatrixKernel.h"
#include <cmath>
#include <stdexcept>

namespace claw {
// At most 64 active named kernel outputs, plus the legacy neutral metadata.
// Only nonzero outputs are written to SKEE, so neutral metadata cannot alter
// its aggregate source calculation or claim additional actual morph keys.
inline constexpr std::size_t maxLinkedCacheMorphs = CLAW_MATRIX_MAX_TARGETS + recognizedMorphs(Sex::female).size();
inline constexpr std::size_t maxObservedOwnMorphs = 128;

inline bool validMorphCache(const Morphs& values, Sex sex, bool linked) {
    if (values.size() > maxLinkedCacheMorphs) return false;
    for (const auto& [name, value] : values)
        if (!morphNameIdentifier(name) || !std::isfinite(value) || value < 0 || value > 1 ||
            (!linked && !recognizedMorph(name, sex))) return false;
    return true;
}

// Called by a snapshot visitor, never while clearing/mutating SKEE storage.
// The exact key comparison preserves other providers even on the same name.
inline void observeOwnMorph(Morphs& values, std::string_view name, std::string_view key,
                            float value, std::string_view ownKey) {
    if (MorphNameLess::compare(key, ownKey) != 0) return;
    if (!morphNameIdentifier(name) || values.size() >= maxObservedOwnMorphs || !values.emplace(name, value).second)
        throw std::runtime_error("invalid or excessive exact-key morph snapshot");
}

inline bool verifyOwnedMorphs(const Morphs& expected, const Morphs& observed, float tolerance) {
    if (!std::isfinite(tolerance) || tolerance < 0 || expected.size() > maxLinkedCacheMorphs || observed.size() > maxObservedOwnMorphs) return false;
    // Both maps already contain unique names in provider order. Each nonzero
    // expectation must consume exactly one key, even below the tolerance.
    auto actual = observed.begin();
    for (const auto& [name, wanted] : expected) {
        if (!morphNameIdentifier(name) || !std::isfinite(wanted)) return false;
        if (wanted == 0) continue;
        if (actual == observed.end() || MorphNameLess::compare(actual->first, name) != 0 ||
            !std::isfinite(actual->second) || std::abs(actual->second - wanted) > tolerance) return false;
        ++actual;
    }
    return actual == observed.end();
}

template <class Clear, class Snapshot>
bool clearOwnedMorphs(const Morphs& observed, Clear&& clear, Snapshot&& snapshot, float tolerance) {
    (void)tolerance; // Key absence is structural, not a coefficient tolerance.
    // Enumeration completed before any mutation. Include stale custom names and
    // nonfinite values: cleanup must recover them, not forget their ownership.
    for (const auto& [name, value] : observed) { (void)value; clear(name); }
    return snapshot().empty();
}
}
