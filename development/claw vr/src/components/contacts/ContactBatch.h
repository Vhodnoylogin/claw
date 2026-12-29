#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <memory>
#include <optional>
#include <span>
#include <string_view>
#include <vector>

namespace claw::vr {
// One bounded group of calls per binding. A callback can outlive the actor,
// so it owns only numeric results and never dereferences a game object.
class ContactBatch {
public:
    static constexpr std::size_t capacity = 32;
    static constexpr std::int32_t pending = -2, unknown = -1, declined = 0, confirmed = 1;
    static constexpr std::int32_t dispatchFailed = -3, invalidReply = -4, sendError = -5;

    static constexpr std::string_view failure(std::int32_t reply) {
        switch (reply) {
        case declined: return "declined";
        case dispatchFailed: return "dispatch";
        case invalidReply: return "non-boolean";
        case sendError: return "exception";
        default: return "missing";
        }
    }

    explicit ContactBatch(std::size_t count) : size(count) {
        for (auto& reply : replies) reply.store(pending);
    }

    void finish(std::size_t position, std::int32_t value) {
        std::int32_t expected = pending;
        replies.at(position).compare_exchange_strong(expected, value);
    }

    std::vector<std::int32_t> collect() const {
        std::vector<std::int32_t> result;
        result.reserve(size);
        for (std::size_t i = 0; i < size; ++i) {
            const auto status = replies.at(i).load();
            if (status == pending) return {};
            result.push_back(status);
        }
        return result;
    }

private:
    const std::size_t size;
    std::array<std::atomic<std::int32_t>, capacity> replies;
};

// The player can change race before either 3D graph has finished changing.
// Missing first-person 3D is allowed. Missing world 3D proves nothing.
template <class Node>
bool receiversAbsent(const auto& layout, Node* body, Node* hands, const auto& contains) {
    if (!body) return false;
    for (const auto& slot : layout) {
        if (slot.active && (contains(body, slot.node) || (hands && contains(hands, slot.node)))) return false;
    }
    return true;
}

// A transfer advances only when the alias polls from the owning world. No
// callback issues further calls. Each phase touches a disjoint set of indices
// spread over the body so an update never removes an entire region at once.
class ContactTransfer {
public:
    enum class Mode { remove, full, delta };
    enum class Phase { detach, place, verify, replace };
    enum class Permission { advance, settle, revoked };
    static constexpr std::size_t slots = 128;
    static constexpr std::size_t lanes = slots / ContactBatch::capacity;
    using Mask = std::array<bool, slots>;
    using Clock = std::chrono::steady_clock;
    static_assert(slots % ContactBatch::capacity == 0);

    struct SavedMap {
        Mask accepted{};
        bool complete{true};
    };

    // Sparse maps are valid for cleanup. Only an exact, complete player
    // reservation can cross a load, and only for a full replacement.
    static std::optional<SavedMap> readMap(const auto& layout, const auto& nodes, const std::vector<bool>& ledger) {
        if (layout.size() != slots || nodes.size() != slots || ledger.size() != slots) return {};
        SavedMap map;
        for (std::size_t i = 0; i < slots; ++i) {
            const auto& slot = layout[i];
            if (slot.active ? std::string_view(nodes[i].c_str()) != slot.node : (ledger[i] || !nodes[i].empty())) return {};
            map.accepted[i] = ledger[i];
            map.complete &= ledger[i] == slot.active;
        }
        return map;
    }

    static bool selectChanges(std::span<const std::int32_t> changes, const Mask& installed, Mask& selected) {
        if (changes.empty() || changes.size() > slots) return false;
        Mask mask{};
        std::int32_t previous = -1;
        for (const auto index : changes) {
            if (index <= previous || index >= static_cast<std::int32_t>(slots) || !installed[index]) return false;
            mask[index] = true;
            previous = index;
        }
        selected = mask;
        return true;
    }

    ContactTransfer(std::int32_t ticket, std::int32_t modelGeneration, std::int32_t snapshot, Mode action,
            const Mask& previous, const Mask& requested, std::int32_t first = -1) :
        id(ticket), generation(modelGeneration), token(snapshot), mode(action), ledger(previous), selected(requested),
        fresh(action == Mode::full && previous == Mask{}) {
        // After rollback try the last refused slot first. If the receiver
        // stays unavailable, do not install and remove its peers repeatedly.
        if (fresh && first >= 0 && static_cast<std::size_t>(first) < slots && selected[first]) {
            selected[first] = false;
            indices[0] = first;
            count = 1;
            probing = true;
        } else selectGroup();
    }

    bool append() const { return phase == Phase::place || phase == Phase::replace; }
    bool done() const { return failed || lane == lanes; }
    std::span<const std::int32_t> group() const { return {indices.data(), count}; }
    std::string_view operation() const {
        if (mode == Mode::remove) return "cleanup";
        switch (phase) {
        case Phase::place: return "attach";
        case Phase::verify: return "verify-removal";
        case Phase::replace: return "replace";
        default: return "detach";
        }
    }

    void fail(std::string_view cause, std::int32_t slot = -1) {
        if (failed) return;
        failed = true;
        failure = cause;
        failedSlot = slot;
    }

    // A loaded skeleton can precede the provider's first positive response.
    // Keep the alias responsive and leave at least half of its 160 polls for
    // ordinary delivery. Never wait on a VM callback or a game thread.
    bool waiting(Clock::time_point now) {
        if (!retryAt || done()) return false;
        if (now < *retryAt && waitingPolls < 80) {
            ++waitingPolls;
            return true;
        }
        retryAt.reset();
        return false;
    }

    unsigned retryCount() const { return retries; }

    void accept(std::span<const std::int32_t> results, Permission permission, Clock::time_point now = Clock::now()) {
        if (done() || results.size() != count) { fail("reply-count"); return; }
        // A fully hidden player can still own the exact in-flight group.
        // Account for its replies before stopping, but never issue the next
        // group or acknowledge the interrupted pose.
        const bool current = permission != Permission::revoked;
        if (!current) fail("revoked");
        else if (permission == Permission::settle) fail("hidden");
        // A saved reservation is not an acknowledgment in the new world.
        // Retry an explicit false only on initial placement. A normal
        // replacement, proof of removal or pose delta still fails closed.
        const bool retryPlacement = phase == Phase::place && (fresh || needsProof);
        std::int32_t refused = -1;
        for (std::size_t i = 0; i < count; ++i) {
            const auto slot = indices[i];
            const auto reply = results[i];
            if (append()) {
                // Unknown appends are cleanup obligations even on revocation.
                if (reply != ContactBatch::declined) ledger[slot] = true;
                if (retryPlacement) declinedPlacements[slot] = reply == ContactBatch::declined;
                if (retryPlacement && reply == ContactBatch::declined) {
                    if (refused < 0) refused = slot;
                } else if (reply != ContactBatch::confirmed) fail(ContactBatch::failure(reply), slot);
            } else if (current && reply == ContactBatch::confirmed) {
                ledger[slot] = false;
            } else if (reply == ContactBatch::declined && mode == Mode::full && phase == Phase::detach) {
                // A missing former index cannot be declared clean. Once the
                // new provider accepts a real contact, require removal of all
                // matching indices, then install the definitive replacement.
                needsProof |= ledger[slot];
            } else fail(ContactBatch::failure(reply), slot);
        }
        if (failed) return;
        if (retryPlacement) {
            // Probe one real slot before retrying the other refusals.
            if (refused >= 0) {
                if (retries == 4) { fail("declined", refused); return; }
                retryAt = now + std::chrono::milliseconds(125 << retries);
                ++retries;
                indices[0] = refused;
                count = 1;
                return;
            }
            // A successful probe is the definitive attachment. Send only
            // the remaining holes, without removing or appending it again.
            if (probing) {
                probing = false;
                selectGroup();
                return;
            }
            if (retries) {
                // The ledger includes old, unresolved indices. Keep it
                // intact, and retry only this lane's explicit refusals.
                collectLane(declinedPlacements);
                if (count) return;
                // Verify and replace the entire lane, including the slots
                // accepted before the retry narrowed the dispatch.
                if (needsProof) collectLane(selected);
            }
        }
        if (mode != Mode::remove) {
            if (phase == Phase::detach) { phase = Phase::place; return; }
            if (phase == Phase::place && needsProof) { phase = Phase::verify; return; }
            if (phase == Phase::verify) { phase = Phase::replace; return; }
        }
        ++lane;
        selectGroup();
    }

    // Empty is pending. One entry means success (1 full, 2 delta, 3 removal).
    // A failure returns the complete conservative ledger, including stale calls.
    std::vector<std::int32_t> output() const {
        if (failed) return {ledger.begin(), ledger.end()};
        if (!done()) return {};
        return {mode == Mode::remove ? 3 : mode == Mode::delta ? 2 : 1};
    }

    const std::int32_t id, generation, token;
    const Mode mode;
    Mask ledger;
    std::shared_ptr<ContactBatch> pending;
    bool failed{};
    std::string_view failure;
    std::int32_t failedSlot{-1};
private:
    void collectLane(const Mask& mask) {
        count = 0;
        for (auto i = lane; i < slots; i += lanes)
            if (mask[i]) indices[count++] = static_cast<std::int32_t>(i);
    }

    void selectGroup() {
        phase = Phase::detach;
        needsProof = false;
        count = 0;
        for (; lane < lanes; ++lane) {
            collectLane(selected);
            if (count) break;
        }
    }
    Mask selected;
    Mask declinedPlacements{};
    const bool fresh;
    bool probing{};
    std::optional<Clock::time_point> retryAt;
    unsigned retries{}, waitingPolls{};
    std::array<std::int32_t, ContactBatch::capacity> indices{};
    std::size_t lane{}, count{};
    Phase phase{Phase::detach};
    bool needsProof{};
};
} // namespace claw::vr
