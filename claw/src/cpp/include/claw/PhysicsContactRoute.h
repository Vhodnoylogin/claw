#pragma once

#include "claw/PhysicsAliasAdmission.h"

#include <cstdint>
#include <optional>
#include <string_view>

namespace claw {

enum class PhysicsContactRoute { stock, equipped, playerAlias };

struct ContactArmorForms {
    std::uint32_t item{}, addon{};
    bool operator==(const ContactArmorForms&) const = default;
};

inline constexpr ContactArmorForms stockContactForms{0xCDD86, 0xCDD87};
inline constexpr std::uint32_t equippedContactItem = 0x801, equippedContactAddon = 0x800;
inline constexpr std::string_view equippedContactPlugin = "test_CLAW - VR Player Body32.esp";
inline constexpr std::string_view equippedEarShape = "head_CLAWHead_CLAWEars";
inline constexpr std::string_view dispatchMarkerPrefix = "CLAW_VR_DISPATCH_PROBE_";

constexpr std::string_view equippedContactModelPath(bool female) {
    return female ? R"(Actors\WerewolfBeast\CLAW\FirstPerson\female\EarWorldTrial.nif)" :
                    R"(Actors\WerewolfBeast\CLAW\FirstPerson\male\EarWorldTrial.nif)";
}

constexpr std::string_view equippedWorldMarker(bool female) {
    return female ? "CLAW_VR_DISPATCH_PROBE_W_F" : "CLAW_VR_DISPATCH_PROBE_W_M";
}

struct PhysicsContactRouteDecision {
    std::optional<PhysicsContactRoute> route;
    PhysicsAliasAdmission aliasAdmission{PhysicsAliasAdmission::unobserved};
};

// The adapter supplies alias evidence only for a suspected alias of its active
// body. A refused alias never reuses a stock or equipped contact bank.
constexpr PhysicsContactRouteDecision selectContactRoute(ContactArmorForms active,
        const std::optional<ContactArmorForms>& fixture, bool isPlayer, bool bufferedEmpty,
        std::string_view worldPath, bool female, const PhysicsAliasObservation* alias = nullptr,
        std::string_view aliasEvaluatorIdentity = {}) {
    if (alias) {
        if (active != stockContactForms || !isPlayer || !bufferedEmpty)
            return {std::nullopt, PhysicsAliasAdmission::actorOrRouteMismatch};
        const auto admission = admitPlayerAliasContact(female, *alias, aliasEvaluatorIdentity);
        const auto route = admission == PhysicsAliasAdmission::admitted
            ? std::optional{PhysicsContactRoute::playerAlias} : std::nullopt;
        return {route, admission};
    }
    if (active == stockContactForms) return {PhysicsContactRoute::stock};
    if (!fixture || !isPlayer || !bufferedEmpty || active != *fixture ||
        active.item >> 24 == 0 || active.item >> 24 >= 0xFE ||
        (active.item & 0xFFFFFF) != equippedContactItem || active.addon != active.item - 1 ||
        !samePhysicsAssetPath(worldPath, equippedContactModelPath(female))) return {};
    return {PhysicsContactRoute::equipped};
}

// Existing callers resolve only stock forms and the dedicated equipped ESP.
constexpr std::optional<PhysicsContactRoute> contactRoute(ContactArmorForms active,
        const std::optional<ContactArmorForms>& fixture, bool isPlayer, bool bufferedEmpty,
        std::string_view worldPath, bool female) {
    return selectContactRoute(active, fixture, isPlayer, bufferedEmpty, worldPath, female).route;
}

} // namespace claw
