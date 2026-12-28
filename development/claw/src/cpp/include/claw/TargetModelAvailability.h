#pragma once
#include <algorithm>
#include <array>
#include <cstddef>
#include <optional>
#include <string>
#include <string_view>

namespace claw {
// Authored third-person CLAW roles, verified in both supplied sexes. These are
// model requirements, never a human body-family or arbitrary morph classifier.
inline constexpr std::array<std::string_view, 4> targetModelRoles{"body", "head", "claws", "fur_tailtip"};
inline constexpr std::size_t targetModelMaxObjects = 512, targetModelMaxGeometries = 64;
inline constexpr std::size_t targetModelMaxChildLinks = 2 * targetModelMaxObjects;
enum class TargetModelCollection { complete, objectLimit, geometryLimit, repeatedObject };
enum class TargetModelAvailability { ready, unloaded, missing, ambiguous, indeterminate, changed };
struct TargetModelObject {
    bool geometry{};
    std::optional<std::size_t> role;
};
struct TargetModelObservation {
    bool rootPresent{};
    TargetModelCollection collection{TargetModelCollection::complete};
    std::size_t objects{}, geometries{}, childLinks{};
    std::array<std::size_t, targetModelRoles.size()> roleObjects{}, roleGeometries{};
};

// Actor-wide role and coat scans share the root with temporary hit marks.
// Keep visiting those objects and counting their child links. A name alone
// cannot exempt a shape. The separate Body32 clone check counts every mesh.
template<class Object>
auto* actorModelGeometry(Object* object) {
    auto* geometry = object->AsGeometry();
    const bool decal = geometry && object->name == "SkinnedDecal" && geometry->AsSkinnedDecalTriShape();
    return decal ? nullptr : geometry;
}

// Empty child slots count towards the traversal limit. Forward them to the
// collector and stop at the first refusal, including on sparse engine nodes.
inline constexpr auto visitModelChildren = [](auto* object, auto&& push) {
    if (const auto* node = object->AsNode()) for (const auto& child : node->GetChildren())
        if (!push(child.get())) return false;
    return true;
};

template<class Node>
bool hasModelPath(const Node* object, const Node* root, std::size_t maxDepth) {
    if (!root) return false;
    for (std::size_t depth = 0; object && depth < maxDepth; ++depth) {
        if (object == root) return true;
        const auto* parent = object->parent;
        if (!parent || std::ranges::none_of(parent->GetChildren(), [object](const auto& child) {
            return child.get() == object;
        })) return false;
        object = parent;
    }
    return false;
}

// Bounded traversal; callbacks are the explicit external-read boundary. The
// same walker is exercised with ordinary fake graphs without engine headers.
// Children must stop enumerating when push returns false. Repeated pointers
// fail closed, so malformed cycles/aliases cannot produce a partial success.
template<std::size_t maxObjects = targetModelMaxObjects,
         std::size_t maxGeometries = targetModelMaxGeometries,
         std::size_t maxChildLinks = targetModelMaxChildLinks,
         class Object, class Describe, class Children>
TargetModelObservation collectTargetModel(Object* root, Describe&& describe, Children&& children) {
    static_assert(maxObjects > 0 && maxGeometries > 0 && maxChildLinks > 0);
    TargetModelObservation result;
    if (!root) return result;
    result.rootPresent = true;
    std::array<Object*, maxObjects> pending{}, visited{};
    std::size_t queued{1}; pending[0] = root;
    while (queued) {
        auto* object = pending[--queued];
        if (std::find(visited.begin(), visited.begin() + result.objects, object) != visited.begin() + result.objects) {
            result.collection = TargetModelCollection::repeatedObject; return result;
        }
        if (result.objects == maxObjects) {
            result.collection = TargetModelCollection::objectLimit; return result;
        }
        visited[result.objects++] = object;
        const auto actual = describe(object);
        if (actual.geometry && ++result.geometries > maxGeometries) {
            result.collection = TargetModelCollection::geometryLimit; return result;
        }
        if (actual.role && *actual.role < targetModelRoles.size()) {
            ++result.roleObjects[*actual.role];
            if (actual.geometry) ++result.roleGeometries[*actual.role];
        }
        if (!children(object, [&](Object* child) {
            // Count empty child slots too: a sparse/malformed child table must
            // not bypass the work bound while contributing no queued objects.
            if (++result.childLinks > maxChildLinks) return false;
            if (!child) return true;
            if (queued == pending.size()) return false;
            pending[queued++] = child;
            return true;
        })) {
            result.collection = TargetModelCollection::objectLimit; return result;
        }
    }
    return result;
}

// Coefficients, optional coats and first-person graphs cannot affect this
// decision. An all-zero valid vector still requires the same world model.
inline TargetModelAvailability targetModelAvailability(const TargetModelObservation& actual, bool current = true) {
    if (!current) return TargetModelAvailability::changed;
    if (!actual.rootPresent) return TargetModelAvailability::unloaded;
    if (actual.collection != TargetModelCollection::complete) return TargetModelAvailability::indeterminate;
    if (std::any_of(actual.roleGeometries.begin(), actual.roleGeometries.end(), [](auto count) { return count > 1; }))
        return TargetModelAvailability::ambiguous;
    if (std::any_of(actual.roleGeometries.begin(), actual.roleGeometries.end(), [](auto count) { return count == 0; }))
        return TargetModelAvailability::missing;
    return TargetModelAvailability::ready;
}

// During SetRace the world root can precede all four wolf shapes. Once
// loaded, even loss of all four shapes must revoke the current model.
inline bool awaitingFirstWolfBody(const TargetModelObservation& actual, bool alreadyLoaded) {
    return !alreadyLoaded && actual.rootPresent && actual.collection == TargetModelCollection::complete &&
        std::ranges::all_of(actual.roleObjects, [](auto count) { return count == 0; }) &&
        std::ranges::all_of(actual.roleGeometries, [](auto count) { return count == 0; });
}

inline std::string targetModelDiagnostic(const TargetModelObservation& actual, bool current = true) {
    switch (targetModelAvailability(actual, current)) {
    case TargetModelAvailability::ready: return {};
    case TargetModelAvailability::unloaded: return "CLAW world target model unloaded";
    case TargetModelAvailability::changed: return "CLAW target model changed during refresh";
    case TargetModelAvailability::indeterminate:
        switch (actual.collection) {
        case TargetModelCollection::objectLimit: return "CLAW target model observation unavailable: object limit";
        case TargetModelCollection::geometryLimit: return "CLAW target model observation unavailable: geometry limit";
        case TargetModelCollection::repeatedObject: return "CLAW target model observation unavailable: repeated object";
        default: return "CLAW target model observation unavailable";
        }
    default: break;
    }
    std::string result{"required CLAW target model unavailable: "};
    for (std::size_t i = 0; i < targetModelRoles.size(); ++i) {
        if (actual.roleGeometries[i] == 1) continue;
        if (result.back() != ' ') result += "; ";
        result += targetModelRoles[i];
        result += actual.roleGeometries[i] > 1 ? "=ambiguous" : actual.roleObjects[i] ? "=not geometry" : "=missing";
    }
    return result;
}
}
