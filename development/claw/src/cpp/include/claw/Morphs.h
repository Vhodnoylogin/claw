#pragma once
#include <algorithm>
#include <compare>
#include <cstdint>
#include <map>
#include <optional>
#include <span>
#include <string>
#include <string_view>

namespace claw {
enum class Sex : std::uint8_t { male, female };
inline constexpr auto morphKey = "CLAW.Distribution";

// Provider-bound names follow SKEE identity; keep the first authored spelling.
// This belongs to the morph adapter, not the semantic-neutral numerical kernel.
struct MorphNameLess {
    using is_transparent = void;
    static constexpr unsigned char fold(unsigned char value) noexcept {
        return value >= 'A' && value <= 'Z' ? static_cast<unsigned char>(value + ('a' - 'A')) : value;
    }
    static constexpr std::weak_ordering compare(std::string_view left, std::string_view right) noexcept {
        const auto count = left.size() < right.size() ? left.size() : right.size();
        for (std::size_t index = 0; index < count; ++index) {
            const auto a = fold(static_cast<unsigned char>(left[index]));
            const auto b = fold(static_cast<unsigned char>(right[index]));
            if (a != b) return a <=> b;
        }
        return left.size() <=> right.size();
    }
    constexpr bool operator()(std::string_view left, std::string_view right) const noexcept {
        return compare(left, right) < 0;
    }
};
using Morphs = std::map<std::string, float, MorphNameLess>;

inline bool profileIdentifier(std::string_view value) {
    if (value.empty() || value.size() > 160 || static_cast<unsigned char>(value.front()) <= 32 || static_cast<unsigned char>(value.back()) <= 32) return false;
    for (const unsigned char c : value) if (c < 32 || c == 127) return false;
    return true;
}
inline bool morphNameIdentifier(std::string_view value) {
    if (!profileIdentifier(value)) return false;
    return std::all_of(value.begin(), value.end(), [](unsigned char ch) { return ch < 127; });
}

// Preserve the provider read order. The final channel is female-only.
inline constexpr std::string_view presetMorphs[]{
    "CLAWArmClawLong", "CLAWArmGirth", "CLAWArmPawSize", "CLAWHeadEarSize",
    "CLAWHeadEarTilt", "CLAWHeadMuzzleLong", "CLAWHeadMuzzleWide", "CLAWHeadSize",
    "CLAWLegCalfGirth", "CLAWLegClawLong", "CLAWLegDigitigrade", "CLAWLegPawSize",
    "CLAWLegThighGirth", "CLAWTailFluff", "CLAWTailLength", "CLAWTailLift",
    "CLAWTorsoBackWide", "CLAWTorsoBellyRound", "CLAWTorsoChestSize", "CLAWTorsoFlankWidth",
    "CLAWTorsoGirth", "CLAWTorsoNeckGirth", "CLAWTorsoShoulderGirth", "CLAWTorsoWaistNarrow",
    "CLAWArmLean", "CLAWLegThighLean", "CLAWLegCalfLean", "CLAWTorsoLean",
    "CLAWArmBiceps", "CLAWArmTriceps", "CLAWTorsoBreastSize"
};
[[nodiscard]] constexpr std::span<const std::string_view> recognizedMorphs(Sex sex) {
    constexpr std::span all{presetMorphs};
    return all.first(sex == Sex::female ? all.size() : all.size() - 1);
}
[[nodiscard]] constexpr std::optional<std::size_t> morphIndex(std::string_view name, Sex sex) {
    const auto names = recognizedMorphs(sex);
    for (std::size_t i = 0; i < names.size(); ++i)
        if (name.size() == names[i].size() && MorphNameLess::compare(name, names[i]) == 0) return i;
    return std::nullopt;
}
[[nodiscard]] constexpr bool recognizedMorph(std::string_view name, Sex sex) {
    return morphIndex(name, sex).has_value();
}
}
