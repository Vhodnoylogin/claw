#pragma once

#include "claw/PosedContactSupport.h"
#include "ContactSphere.h"
#include <string_view>

#define CLAW_PHYSICS_POSED_VR_SUPPORT 1
#define CLAW_VR_CONTACTS 1

namespace claw::physics {
struct PoseShapeRoute {
    std::string_view name, bodyTri;
    std::size_t vertices, triangles, bones;
};

// Slot in a particular skinned geometry. A receiver is a separate, unweighted
// skeleton leaf. Even identical names in two palettes need separate inputs.
struct ContactFrame {
    int shape, index;
    std::string_view name;
    bool receiver() const { return shape < 0; }
};

struct CompiledPosedVRSupport {
    std::string_view modelIdentity;
    std::span<const std::string_view> bones, morphs;
    std::span<const std::size_t> slotIndexes;
    PosedContactModel model;
    std::span<const PoseShapeRoute> shapes;
    std::span<const ContactFrame> frames;
    std::span<const AuthoredSphereAnchor> anchors;
};

// One linear pass at initialization avoids thousands of compiler-evaluated
// subspans in each generated translation unit.
struct FieldRange { Vec3 weight; std::size_t begin, count; };
inline std::vector<PoseVertexFields> makeFields(std::span<const FieldRange> ranges,
        std::span<const PoseMorphDelta> deltas) {
    std::vector<PoseVertexFields> fields;
    fields.reserve(ranges.size());
    for (const auto& r : ranges) {
        if (r.begin > deltas.size() || r.count > deltas.size() - r.begin)
            throw std::invalid_argument("Invalid VR morph range");
        fields.push_back({r.weight, deltas.subspan(r.begin, r.count)});
    }
    return fields;
}

struct VRPlan {
    CompiledPosedVRSupport pose;
    Model layout;
    PosedContactSupport fitter;

    explicit VRPlan(CompiledPosedVRSupport input) : pose(input), fitter(pose.model) {
        if (pose.slotIndexes.size() != pose.model.regions.size() || pose.frames.size() != pose.bones.size() ||
            pose.frames.size() != pose.model.boneCount || pose.morphs.size() != pose.model.morphCount)
            throw std::invalid_argument("Inconsistent VR contact plan");
        layout.identity = pose.modelIdentity;
        for (auto name : pose.morphs) layout.morphs.emplace_back(name);
        layout.slots.resize(128);
        for (auto& slot : layout.slots) slot.active = false;
        for (std::size_t i = 0; i < pose.slotIndexes.size(); ++i) {
            const auto index = pose.slotIndexes[i], owner = pose.model.regions[i].owner;
            if (index >= layout.slots.size() || (i && index <= pose.slotIndexes[i-1]) ||
                owner >= pose.frames.size() || !pose.frames[owner].receiver())
                throw std::invalid_argument("Unowned VR contact region");
            auto& slot = layout.slots[index];
            slot.active = true;
            slot.node = pose.bones[owner];
        }
        if (layout.slots[20].active != !pose.anchors.empty() ||
            (!pose.anchors.empty() && layout.slots[20].node != "CLAWContactNoseReceiver"))
            throw std::invalid_argument("Unexpected VR muzzle geometry");
    }

    std::vector<Capsule> evaluate(std::span<const PoseAffine> skin, std::span<const PoseAffine> toReceiver,
            std::span<const double> scales, double weight, std::span<const double> values,
            std::span<const Capsule> previous = {}) const {
        if (scales.size() != pose.frames.size()) throw std::invalid_argument("Missing VR frame scales");
        std::vector<Vec3> points(pose.model.vertices.size()), scratch;
        std::vector<Capsule> result(pose.slotIndexes.size());
        fitter.skin(skin, weight, values, points);
        fitter.fit(toReceiver, points, scratch, result, previous, PoseCapsulePrecision::provider,
            [&](std::size_t i, const std::vector<Vec3>& support, double padding) {
                if (pose.slotIndexes[i] == 20)
                    return FitAuthoredContactSphere(support, pose.anchors, values, weight);
                return Fit(support, padding);
            });

        // VRIK's rotation can drift away from orthogonality. CBPC transforms
        // endpoints by that matrix but scales the radius by the node scalar.
        // Check the actual skinned points, including retained delta slots.
        for (std::size_t i = 0; i < result.size(); ++i) {
            const auto& region = pose.model.regions[i];
            const auto& frame = skin[region.owner];
            const double scale = scales[region.owner];
            if (!std::isfinite(scale) || scale <= 0.) throw std::invalid_argument("Invalid VR receiver scale");
            auto& row = result[i];
            const Capsule axis{TransformPosePoint(frame, row.p1), TransformPosePoint(frame, row.p2), 0.};
            double radius = row.radius;
            for (const auto vertex : pose.model.slotPoints.subspan(region.first, region.count)) {
                const double required = CapsuleDistance(points[vertex], axis) / scale;
                if (!std::isfinite(required)) throw std::invalid_argument("Invalid VR contact distance");
                radius = std::max(radius, required);
            }
            row.radius = EnclosingProviderRadius(radius);
        }
        return result;
    }
};

const VRPlan& WorldMale();
const VRPlan& WorldFemale();
const VRPlan& PlayerMale();
const VRPlan& PlayerFemale();
inline const VRPlan& ContactPlan(bool female, bool player) {
    if (player) return female ? PlayerFemale() : PlayerMale();
    return female ? WorldFemale() : WorldMale();
}
} // namespace claw::physics
