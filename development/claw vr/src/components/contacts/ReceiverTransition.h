#pragma once

#include <chrono>
#include <cstddef>
#include <cstdint>
#include <string_view>
#include <utility>

namespace claw::vr {

// CBPC can enumerate the new race against the outgoing player graph. Expose
// the names it will need, without a mesh, skin weights or contact primitives.
// This branch has no anatomical parents. resolveFrames cannot accept it as a
// source of poses. Only the task that holds the tree pins may mutate the tree.
template<class Pin>
class ReceiverTransition {
public:
    using Clock = std::chrono::steady_clock;
    static constexpr std::string_view marker = "CLAWReceiverTransition";

    bool active() const { return parent_.get() != nullptr; }

    // Build off-tree. A partial set, an existing name or any failed child
    // attachment leaves both the live graph and the previous owner untouched.
    bool prepare(std::uint64_t world, Clock::time_point now, Pin parent, const auto& pose,
                 const auto& contains, const auto& makeNode) {
        if (active() || !world || !parent || pose.frames.size() != pose.bones.size() || contains(marker))
            return false;
        auto group = makeNode(marker);
        if (!group) return false;
        bool ready = false;
        for (std::size_t i = 0; i < pose.frames.size(); ++i) {
            if (!pose.frames[i].receiver()) continue;
            const auto name = pose.bones[i];
            if (name.empty() || contains(name)) return false;
            auto node = makeNode(name);
            if (!node) return false;
            group->AttachChild(node.get(), false);
            if (node->parent != group.get()) return false;
            ready = true;
        }
        if (!ready) return false;
        parent->AttachChild(group.get(), false);
        if (group->parent != parent.get()) return false;
        parent_ = std::move(parent);
        group_ = std::move(group);
        world_ = world;
        // Bound retention if an effect is interrupted before the graph changes.
        expiry_ = now + timeout;
        return true;
    }

    bool retire(std::uint64_t world, Clock::time_point now, const void* body, bool paused = false) {
        if (!active()) return false;
        const bool owned = group_->parent == parent_.get();
        // A paused menu can outlast the power's wind-up. It never extends
        // ownership across a world or skeleton replacement.
        if (paused) expiry_ = now + timeout;
        if (owned && world && world == world_ && body == parent_.get() && now < expiry_) return false;
        if (owned) parent_->DetachChild(group_.get());
        group_.reset();
        parent_.reset();
        return true;
    }

private:
    static constexpr auto timeout = std::chrono::seconds(10);
    Pin parent_, group_;
    std::uint64_t world_{};
    Clock::time_point expiry_{};
};

} // namespace claw::vr
