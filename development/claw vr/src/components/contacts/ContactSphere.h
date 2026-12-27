#pragma once

#include "claw/PhysicsFit.h"

#include <limits>
#include <span>

namespace claw::physics {
struct AuthoredSphereAnchor {
    std::array<float, 32> morphs{};
    float weight{};
    Vec3 restSupportCentroid{};
    Vec3 center{};
    double radius{};
};

inline Vec3 ContactCentroid(std::span<const Vec3> support) {
    if (support.size() < 2) throw std::invalid_argument("Sphere requires exact support vertices");
    Vec3 center{};
    for (const auto& point : support) {
        if (!finite(point)) throw std::invalid_argument("Nonfinite sphere support");
        center = add(center, point);
    }
    const auto share = 1. / static_cast<double>(support.size());
    for (auto& value : center) value *= share;
    if (!finite(center)) throw std::invalid_argument("Nonfinite sphere centroid");
    return center;
}

inline bool IsContactUnitValue(double value) {
    return std::isfinite(value) && value >= 0. && value <= 1.;
}

inline Capsule FitAuthoredContactSphere(std::span<const Vec3> support, std::span<const AuthoredSphereAnchor> anchors,
        std::span<const double> morphs, double weight) {
    if (anchors.empty() || anchors.size() > 8 || morphs.empty() || morphs.size() > 32 ||
        !IsContactUnitValue(weight) || !std::all_of(morphs.begin(), morphs.end(), IsContactUnitValue))
        throw std::invalid_argument("Invalid sphere input or anchor count");
    const auto current = ContactCentroid(support);
    std::array<double, 8> distances{};
    double nearest = std::numeric_limits<double>::infinity();
    std::size_t nearestIndex = 0;
    for (std::size_t index = 0; index < anchors.size(); ++index) {
        const auto& anchor = anchors[index];
        if (!finite(anchor.center) || !finite(anchor.restSupportCentroid) ||
            !std::isfinite(anchor.radius) || anchor.radius <= 0. ||
            !IsContactUnitValue(anchor.weight) ||
            !std::all_of(anchor.morphs.begin(), anchor.morphs.end(), IsContactUnitValue))
            throw std::invalid_argument("Invalid authored sphere anchor");
        const auto metric = [](float left, float right) {
            const auto difference = static_cast<double>(left) - static_cast<double>(right);
            return difference * difference;
        };
        double distance = metric(static_cast<float>(weight), anchor.weight);
        for (std::size_t morph = 0; morph < morphs.size(); ++morph)
            distance += metric(static_cast<float>(morphs[morph]), anchor.morphs[morph]);
        if (distance == 0. && nearest == 0.) throw std::invalid_argument("Ambiguous authored sphere anchors");
        distances[index] = distance;
        if (distance < nearest) {
            nearest = distance;
            nearestIndex = index;
        }
    }

    const auto& selected = anchors[nearestIndex];
    auto center = add(selected.center, add(current, selected.restSupportCentroid, -1.));
    double radius = selected.radius;
    if (nearest > 0.) {
        Vec3 weighted{};
        double sum = 0., mixedRadius = 0.;
        for (std::size_t index = 0; index < anchors.size(); ++index) {
            const auto share = nearest / distances[index];
            weighted = add(weighted, add(anchors[index].center, anchors[index].restSupportCentroid, -1.), share);
            mixedRadius += anchors[index].radius * share;
            sum += share;
        }
        center = add(current, weighted, 1. / sum);
        radius = mixedRadius / sum;
    }

    for (auto& coordinate : center) coordinate = static_cast<float>(coordinate);
    if (!finite(center)) throw std::invalid_argument("Provider sphere center is unrepresentable");
    for (const auto& point : support) {
        const auto displacement = add(point, center, -1.);
        radius = std::max(radius, std::sqrt(dot(displacement, displacement)));
    }
    auto r = static_cast<float>(radius);
    if (static_cast<double>(r) < radius) r = std::nextafter(r, std::numeric_limits<float>::infinity());
    if (!std::isfinite(r) || r <= 0.) throw std::invalid_argument("Provider sphere radius is unrepresentable");
    return {center, center, r};
}
} // namespace claw::physics
