#pragma once

#include "claw/PhysicsAliasAdmission.h"

namespace claw::vr {

// Validate the full unpublished template before detaching or revealing anything.
// Child order is an engine detail. Duplicate labels and cross-linked TRIs fail closed.
inline constexpr std::size_t templateSize = 2 * playerAliasContactShapes.size() - 1;
struct TemplateShape {
    std::string_view name, tri;
};
struct Selection {
    std::string_view name;
    bool keep{}, visible{};
};

inline std::optional<std::array<Selection, templateSize>> selectPlayerShapes(
        bool female, std::span<const TemplateShape> children) {
    if (children.size() != templateSize) return std::nullopt;
    std::array<Selection, templateSize> result{};
    std::array<std::array<bool, playerAliasContactShapes.size()>, 2> seen{};
    for (std::size_t i = 0; i < children.size(); ++i) {
        const auto& child = children[i];
        const bool isFemale = samePhysicsAssetPath(child.name.substr(0, 7), "CLAW_F_");
        if ((!isFemale && !samePhysicsAssetPath(child.name.substr(0, 7), "CLAW_M_")) ||
            !samePhysicsAssetPath(child.tri, playerAliasContactTri(isFemale))) return std::nullopt;
        const auto label = child.name.substr(7);
        const auto& table = playerAliasContactShapes;
        const auto it = std::ranges::find_if(table, [&](const auto& row) {
            return std::ranges::equal(label, row.name, {}, physicsAsciiLower);
        });
        if (it == table.end() || !(isFemale ? it->female : it->male).vertices ||
            seen[isFemale][it - table.begin()]) return std::nullopt;
        seen[isFemale][it - table.begin()] = true;
        result[i] = {label, female == isFemale, it->visible};
    }
    return result;
}

} // namespace claw::vr
