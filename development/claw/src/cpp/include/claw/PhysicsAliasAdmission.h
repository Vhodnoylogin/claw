#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>

namespace claw {

constexpr char physicsAsciiLower(char c) {
    return c >= 'A' && c <= 'Z' ? static_cast<char>(c - 'A' + 'a') : c;
}

constexpr bool samePhysicsAssetPath(std::string_view observed, std::string_view expected) {
    const auto normalize = [](char c) { return c == '/' ? '\\' : physicsAsciiLower(c); };
    return std::ranges::equal(observed, expected, {}, normalize, normalize);
}

constexpr std::string_view playerAliasContactTri(bool female) {
    return female ? R"(Actors\WerewolfBeast\CLAW\FirstPerson\female\Body.tri)" :
                    R"(Actors\WerewolfBeast\CLAW\FirstPerson\male\Body.tri)";
}

struct PhysicsAliasAssetPins {
    std::string_view lowNif, highNif, legacyNif, tri;
    bool operator==(const PhysicsAliasAssetPins&) const = default;
};

constexpr PhysicsAliasAssetPins playerAliasContactPins(bool female) {
    const auto nif = female ? "dcda618f72a979a26672062ab944c310004523af3158980457f7987b20f67eb3" :
                             "34c280773d04449eb62b92e64e4f87fa4fac11e0115e895e8ff43050aca849d0";
    const auto tri = female ? "b7a700cddc5cabc31068675f020e1d4bba4c9cdda2847dfc6d9fbb692c8fe845" :
                             "71dec56941e491d49f05e81010c04cf41fb86a75bca28a6ce5984f75df062849";
    return {nif, nif, "48cc37cae134a3dbdfa97ec6c2047fbb1d3db5b34e6647e232ff4e96d2dcad0c", tri};
}

inline constexpr std::string_view playerAliasContactModel =
    "CLAW.Physics.PlayerAlias.12746d4c8012d39aa203cdfaeccad530dea052f72ac90eb1ce31a23f56d0dbee";

// A split NIF may retain empty material sections (e.g. VR fur_arms).
// The nonempty sections still need a complete indexed triangle list.
template<class Partitions>
std::optional<std::uint32_t> indexedPhysicsTriangles(const Partitions& parts) {
    if (parts.size() > 256) return std::nullopt;
    std::uint32_t count{};
    for (const auto& row : parts) {
        if (row.strips) return std::nullopt;
        if (!row.vertices && !row.triangles) continue;
        if (!row.triangles || !row.triList) return std::nullopt;
        count += row.triangles;
    }
    if (!count) return std::nullopt;
    return count;
}

struct PhysicsAliasShapeExtent {
    std::uint32_t vertices{}, triangles{}, bones{};
    bool operator==(const PhysicsAliasShapeExtent&) const = default;
};

struct PhysicsAliasShapeSpec {
    std::string_view name;
    PhysicsAliasShapeExtent male, female;
    bool visible;
};

// The two player bodies share a visible roster. The male body
// also retains a culled genitals shape. All rows refer to active Body32 only.
inline constexpr std::array<PhysicsAliasShapeSpec, 22> playerAliasContactShapes{{
    {"body", {18359, 34195, 65}, {18359, 34195, 65}, true},
    {"body_clawchest", {1310, 2329, 18}, {2166, 3850, 20}, true},
    {"chestblend", {698, 410, 10}, {1410, 820, 12}, true},
    {"chestblend_clawhead", {724, 416, 9}, {12, 6, 11}, false},
    {"claws", {3798, 6912, 14}, {3798, 6912, 14}, true},
    {"eyes", {322, 576, 1}, {322, 576, 1}, false},
    {"fur_arms", {1056, 704, 8}, {1056, 704, 8}, true},
    {"fur_back", {27293, 19295, 24}, {28409, 19995, 24}, true},
    {"fur_back_clawhead", {3786, 2454, 23}, {2670, 1754, 23}, false},
    {"fur_belly", {10086, 7222, 15}, {10750, 7658, 17}, true},
    {"fur_belly_clawhead", {724, 476, 14}, {60, 40, 16}, false},
    {"fur_chest", {360, 240, 8}, {492, 328, 10}, true},
    {"fur_chest_clawhead", {2212, 1464, 7}, {2080, 1376, 9}, false},
    {"fur_face", {2724, 1800, 6}, {2724, 1800, 6}, false},
    {"fur_shoulders", {4806, 3196, 18}, {4806, 3196, 20}, true},
    {"fur_shoulders_clawhead", {204, 136, 17}, {204, 136, 19}, false},
    {"fur_tailtip", {1056, 704, 3}, {1056, 704, 3}, true},
    {"furfaceblend", {5448, 3600, 6}, {5448, 3600, 6}, false},
    {"genitals", {886, 1760, 1}, {}, false},
    {"head", {8254, 15127, 17}, {7429, 13606, 19}, false},
    {"mouth", {5514, 9232, 2}, {5514, 9232, 2}, false},
    {"scalpfurblend", {426, 250, 5}, {426, 250, 5}, false},
}};

struct PhysicsAliasShapeObservation {
    std::string_view name, bodyTri;
    // Use positive effective counts from the shape or a verified skin partition.
    PhysicsAliasShapeExtent extent;
    std::optional<bool> visible;
};

struct PhysicsAliasObservation {
    std::uint32_t player{}, base{}, race{};
    bool vrRuntime{}, completeActiveClone{}, worldCloneAttached{}, distinctViewRoots{}, alternateBodyEmpty{};
    std::span<const PhysicsAliasShapeObservation> shapes;
    // Digests are obtained from the effective VFS winners for this observation.
    PhysicsAliasAssetPins assets;
};

enum class PhysicsAliasAdmission {
    unobserved, actorOrRouteMismatch, assetMismatch, shapeMismatch,
    evaluatorUnavailable, evaluatorMismatch, admitted, hidden
};

// Lifetime of a single player binding. An inconsistent scan never grants a
// route. Withdraw the previous one and confirm on an independent scan before
// permanently blocking a known player. Scans while Journal hides the body
// cannot confirm a persistent mismatch. Resume only on a full new match.
class PhysicsAliasRecheck {
public:
    constexpr bool suspend(PhysicsAliasAdmission result, bool hadAlias, bool journalOpen) {
        const bool mismatch = hadAlias && result == PhysicsAliasAdmission::shapeMismatch;
        pending = mismatch && !journalOpen && !pending;
        return pending || (mismatch && journalOpen) || result == PhysicsAliasAdmission::hidden;
    }
private:
    bool pending{};
};

constexpr PhysicsAliasAdmission admitPlayerAliasContact(bool female, const PhysicsAliasObservation& observation,
        std::string_view evaluatorIdentity) {
    if (!observation.vrRuntime || observation.player != 0x14 || observation.base != 7 || observation.race != 0xCDD84 ||
        !observation.completeActiveClone || !observation.worldCloneAttached ||
        !observation.distinctViewRoots || !observation.alternateBodyEmpty)
        return PhysicsAliasAdmission::actorOrRouteMismatch;

    if (observation.assets != playerAliasContactPins(female)) return PhysicsAliasAdmission::assetMismatch;
    if (observation.shapes.size() != (female ? 21U : 22U)) return PhysicsAliasAdmission::shapeMismatch;
    std::array<bool, playerAliasContactShapes.size()> seen{};
    bool allHidden = true, visibilityMatches = true;
    for (const auto& shape : observation.shapes) {
        const auto slot = std::ranges::find_if(playerAliasContactShapes, [&](const auto& expected) {
            return std::ranges::equal(shape.name, expected.name, {}, physicsAsciiLower);
        });
        if (slot == playerAliasContactShapes.end()) return PhysicsAliasAdmission::shapeMismatch;
        const auto index = static_cast<std::size_t>(slot - playerAliasContactShapes.begin());
        const auto expectedExtent = female ? slot->female : slot->male;
        if (seen[index] || !expectedExtent.vertices || shape.extent != expectedExtent || !shape.visible.has_value() ||
            !samePhysicsAssetPath(shape.bodyTri, playerAliasContactTri(female)))
            return PhysicsAliasAdmission::shapeMismatch;
        allHidden &= !*shape.visible;
        visibilityMatches &= *shape.visible == slot->visible;
        seen[index] = true;
    }
    if (!visibilityMatches && !allHidden) return PhysicsAliasAdmission::shapeMismatch;
    if (evaluatorIdentity.empty()) return PhysicsAliasAdmission::evaluatorUnavailable;
    if (evaluatorIdentity != playerAliasContactModel) return PhysicsAliasAdmission::evaluatorMismatch;
    // A menu can cull an entire valid clone through an ancestor. Its pose
    // is unusable until all ten visible parts are observed again.
    return allHidden ? PhysicsAliasAdmission::hidden : PhysicsAliasAdmission::admitted;
}

} // namespace claw
