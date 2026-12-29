#include "VRContacts.h"
#include "ContactBatch.h"
#include "ReceiverTransition.h"
#include <algorithm>
#include <cassert>
#include <iomanip>
#include <iostream>
using namespace claw::physics;
using Permission = claw::vr::ContactTransfer::Permission;

constexpr PoseAffine unit{1,0,0,0, 0,1,0,0, 0,0,1,0};

// A refusal can occur anywhere in a sparse layout. Model the provider's
// actual set independently, including cleanup after exhausting the budget.
static void checkRefusals(const claw::vr::ContactTransfer::Mask& layout) {
    using Transfer = claw::vr::ContactTransfer;
    using Mode = Transfer::Mode;
    for (int slot = 0; slot < static_cast<int>(layout.size()); ++slot) {
        if (!layout[slot]) continue;
        for (int hint : {-1, slot}) for (int declines = 1; declines <= 5; ++declines) {
            Transfer work(1, 6, 3, Mode::full, {}, layout, hint);
            Transfer::Mask installed{};
            auto now = Transfer::Clock::time_point{};
            int remaining = declines, groups = 0;
            while (!work.done()) {
                now += std::chrono::seconds(2);
                ++groups;
                const bool waiting = work.waiting(now);
                assert(!waiting && !work.group().empty() && groups <= 20);
                std::vector<std::int32_t> replies;
                for (int i : work.group()) {
                    assert(layout.at(i) && !installed[i]);
                    const bool decline = work.append() && i == slot && remaining;
                    if (decline) --remaining;
                    installed[i] = work.append() && !decline;
                    replies.push_back(installed[i]);
                }
                work.accept(replies, Permission::advance, now);
                assert(work.ledger == installed);
            }
            assert(!remaining && work.failed == (declines == 5));
            if (!work.failed) {
                assert(installed == layout && work.output() == std::vector<std::int32_t>{1});
                continue;
            }
            assert(work.failedSlot == slot && work.output().size() == layout.size());
            if (hint == slot) assert(installed == Transfer::Mask{});
            Transfer cleanup(2, 6, 0, Mode::remove, installed, work.ledger);
            while (!cleanup.done()) {
                for (int i : cleanup.group()) {
                    assert(installed.at(i));
                    installed[i] = false;
                }
                cleanup.accept(std::vector<std::int32_t>(cleanup.group().size(), 1), Permission::advance);
            }
            assert(!cleanup.failed && installed == Transfer::Mask{} && cleanup.ledger == installed);
        }
    }
}

// A loaded human save owns the old indices, even if the provider has
// forgotten some of them. Model the provider separately from the save.
static void checkReloadedReservations(const claw::vr::ContactTransfer::Mask& saved, bool female) {
    using Transfer = claw::vr::ContactTransfer;
    using Mode = Transfer::Mode;
    const auto exercise = [&](Transfer::Mask installed) {
        const bool empty = installed == Transfer::Mask{};
        const bool complete = installed == saved;
        std::size_t groups = 0;
        const auto step = [&](Transfer& transfer) {
            ++groups;
            assert(!transfer.group().empty() && groups <= 6 * Transfer::lanes);
            std::vector<std::int32_t> replies;
            for (const int index : transfer.group()) {
                assert(saved.at(index));
                if (transfer.append()) assert(!installed[index]);
                replies.push_back(transfer.append() || installed[index]);
                installed[index] = transfer.append();
            }
            transfer.accept(replies, Permission::advance);
        };

        Transfer cleanup(1, 14, 0, Mode::remove, saved, saved);
        assert(cleanup.group().size() == (female ? 27 : 24));
        auto expected = saved;
        while (!cleanup.done()) {
            for (int i : cleanup.group()) if (installed[i]) expected[i] = false;
            step(cleanup);
        }
        assert(cleanup.ledger == expected);
        if (complete) {
            assert(!cleanup.failed && cleanup.output() == std::vector<std::int32_t>{3});
        } else {
            assert(cleanup.failed && cleanup.failure == "declined" && cleanup.output().size() == saved.size());
        }

        Transfer fresh(2, 17, 1, Mode::full, cleanup.ledger, saved);
        if (empty) {
            step(fresh); // No prior slot found.
            step(fresh); // The provider accepted the first group.
            assert(!fresh.append() && !fresh.done());
            // Without a confirmed removal this group cannot be replaced.
            auto denied = fresh;
            std::vector<std::int32_t> replies(denied.group().size(), 1);
            replies.front() = 0;
            denied.accept(replies, Permission::advance);
            assert(denied.done() && denied.failed && denied.ledger[denied.group().front()]);
        }
        while (!fresh.done()) step(fresh);
        assert(fresh.output() == std::vector<std::int32_t>{1});
        assert(installed == saved && fresh.ledger == saved);
        Transfer end(3, 18, 0, Mode::remove, fresh.ledger, fresh.ledger);
        while (!end.done()) step(end);
        assert(!end.failed && installed == Transfer::Mask{} && end.ledger == installed);
    };

    for (std::size_t i = 0; i < saved.size(); ++i) {
        if (!saved[i]) continue;
        Transfer::Mask single{};
        single[i] = true;
        exercise(single);
    }
    // Include empty, complete, and each combination of surviving groups.
    // An absent first group alone declines 27 female or 24 male removals.
    for (unsigned mask = 0; mask < (1U << Transfer::lanes); ++mask) {
        Transfer::Mask installed{};
        for (std::size_t i = 0; i < saved.size(); ++i)
            installed[i] = saved[i] && (mask & (1U << (i % Transfer::lanes)));
        exercise(installed);
    }
    // Mix accepted and declined removals inside every group.
    for (unsigned parity : {0U, 1U}) {
        Transfer::Mask mixed{};
        for (std::size_t i = 0; i < saved.size(); ++i)
            mixed[i] = saved[i] && ((i / Transfer::lanes) % 2 == parity);
        exercise(mixed);
    }
}

// A previous world reserved the indices but the provider has no live
// regions yet. Do not use the reservation bits to pick retry candidates.
static void checkReloadedRefusals(const claw::vr::ContactTransfer::Mask& saved) {
    using Transfer = claw::vr::ContactTransfer;
    using Mode = Transfer::Mode;
    using Mask = Transfer::Mask;
    for (std::size_t slot = 0; slot < saved.size(); ++slot) {
        if (!saved[slot]) continue;
        for (int refusals = 1; refusals <= 5; ++refusals) {
            Transfer work(1, 17, 4, Mode::full, saved, saved);
            Mask installed{}, verified{};
            auto now = Transfer::Clock::time_point{};
            int remaining = refusals;
            unsigned groups = 0;
            while (!work.done()) {
                now += std::chrono::seconds(2);
                ++groups;
                assert(groups <= 4 * Transfer::lanes + 5 && !work.waiting(now) && !work.group().empty());
                std::vector<std::int32_t> replies;
                for (int i : work.group()) {
                    assert(saved[i]);
                    if (work.operation() == "verify-removal") {
                        assert(installed[i] && !verified[i]);
                        verified[i] = true;
                    }
                    if (work.append()) {
                        assert(!installed[i]);
                        const bool decline = i == static_cast<int>(slot) && remaining;
                        if (decline) --remaining;
                        installed[i] = !decline;
                        replies.push_back(installed[i]);
                    } else {
                        replies.push_back(installed[i]);
                        installed[i] = false;
                    }
                }
                work.accept(replies, Permission::advance, now);
                if (work.waiting(now)) {
                    assert(work.group().size() == 1 && work.group().front() == static_cast<int>(slot));
                    assert(work.ledger == saved && work.output().empty());
                }
            }
            assert(!remaining && work.failed == (refusals == 5));
            assert(work.ledger == saved);
            if (work.failed) {
                assert(work.failure == "declined" && !installed[slot] && work.retryCount() == 4);
            } else {
                assert(installed == saved && verified == saved && work.output() == std::vector<std::int32_t>{1});
            }
        }
    }

    // First reload in VR: all 27 (female) or 24 (male) appends declined.
    // After the probe succeeds, only the remaining slots get an append.
    Transfer early(1, 17, 4, Mode::full, saved, saved);
    const auto answer = [](Transfer& tx, int value) {
        tx.accept(std::vector<std::int32_t>(tx.group().size(), value), Permission::advance);
    };
    const std::vector<int> lane(early.group().begin(), early.group().end());
    answer(early, 0);
    answer(early, 0);
    assert(!early.failed && early.retryCount() == 1 && early.ledger == saved);
    assert(early.group().size() == 1 && early.group().front() == lane.front());
    assert(!early.waiting(Transfer::Clock::now() + std::chrono::seconds(1)));
    for (const auto permission : {Permission::settle, Permission::revoked}) {
        auto interrupted = early;
        interrupted.accept(std::array{0}, permission);
        assert(interrupted.failed && interrupted.ledger == saved && interrupted.retryCount() == 1);
    }
    answer(early, 1);
    assert(std::equal(early.group().begin(), early.group().end(), lane.begin() + 1, lane.end()));
    auto lost = early;
    answer(lost, claw::vr::ContactBatch::unknown);
    assert(lost.failed && lost.failure == "missing" && lost.ledger == saved);
    answer(early, 1);
    assert(early.operation() == "verify-removal");
    assert(std::equal(early.group().begin(), early.group().end(), lane.begin(), lane.end()));
    auto refused = early;
    answer(refused, 0);
    assert(refused.failed && refused.failure == "declined" && refused.ledger == saved);
    answer(early, 1);
    assert(early.operation() == "replace");
    assert(std::equal(early.group().begin(), early.group().end(), lane.begin(), lane.end()));
    auto finalFailure = early;
    answer(finalFailure, 0);
    assert(finalFailure.failed && finalFailure.retryCount() == 1 && !finalFailure.ledger[lane.front()]);
    answer(early, 1);
    while (!early.done()) answer(early, early.operation() != "detach");
    assert(!early.failed && early.ledger == saved);
}

// Interrupt each lane immediately before the VM returns. A stale owner
// retains reservations. A live owner must never detach the same index twice.
static void checkInterruptedGroups(const claw::vr::ContactTransfer::Mask& layout) {
    using Transfer = claw::vr::ContactTransfer;
    using Mode = Transfer::Mode;
    for (const auto mode : {Mode::delta, Mode::full}) {
        Transfer active(1, 6, 3, mode, layout, layout);
        auto installed = layout;
        while (!active.done()) {
            auto interrupted = active;
            auto revoked = active;
            std::vector<std::int32_t> ok(active.group().size(), 1);
            const auto prior = installed;
            for (int slot : active.group()) {
                assert(installed[slot] != active.append());
                installed[slot] = active.append();
            }
            revoked.accept(ok, Permission::revoked);
            assert(revoked.failed && revoked.failure == "revoked");
            assert(revoked.ledger == (active.append() ? installed : prior));
            interrupted.accept(ok, Permission::settle);
            assert(interrupted.failed && interrupted.failure == "hidden");
            assert(interrupted.output().size() == Transfer::slots && interrupted.ledger == installed);

            auto remaining = installed;
            Transfer cleanup(2, 7, 0, Mode::remove, interrupted.ledger, interrupted.ledger);
            while (!cleanup.done()) {
                for (int slot : cleanup.group()) {
                    assert(remaining[slot]);
                    remaining[slot] = false;
                }
                cleanup.accept(std::vector<std::int32_t>(cleanup.group().size(), 1), Permission::advance);
            }
            assert(!cleanup.failed && remaining == Transfer::Mask{} && cleanup.ledger == remaining);
            active.accept(ok, Permission::advance);
        }
        assert(!active.failed && active.ledger == layout);
    }
}

// The external MorphBench check supplies an independent set of rest frames or
// a captured game snapshot. Owner matrices are inverted here, just as in game.
static void checkTransition(const auto& plan) {
    struct Node : std::enable_shared_from_this<Node> {
        std::string_view name;
        Node* parent{};
        std::vector<std::shared_ptr<Node>> children;
        void AttachChild(Node* node, bool) {
            children.push_back(node->shared_from_this());
            node->parent = this;
        }
        void DetachChild(Node* node) {
            assert(node->parent == this);
            node->parent = nullptr;
            std::erase_if(children, [node](const auto& x){ return x.get() == node; });
        }
    };
    using Pin = std::shared_ptr<Node>;
    using Window = claw::vr::ReceiverTransition<Pin>;
    const auto make = [](std::string_view name) {
        auto node = std::make_shared<Node>();
        node->name = name;
        return node;
    };
    const auto blank = [](std::string_view){ return false; };
    auto outgoing = make("human"), incoming = make("beast"), sibling = make("foreign");
    outgoing->AttachChild(sibling.get(), false);
    Window window;
    const auto now = std::chrono::steady_clock::time_point{};
    auto prepare = [&] { return window.prepare(1, now, outgoing, plan.pose, blank, make); };
    std::string_view collision;
    for (const auto& slot : plan.layout.slots) if (slot.active) collision = slot.node;
    assert(!collision.empty());
    assert(!window.prepare(1, now, outgoing, plan.pose, [&](auto name){return name == collision;}, make));
    assert(!window.prepare(1, now, outgoing, plan.pose, blank, [&](auto name){return name == collision ? Pin{} : make(name);}));
    assert(!window.active() && outgoing->children.size() == 1);

    // CBPC may enumerate either graph. Every active slot has exactly one
    // matching leaf even if the race changes before the root.
    assert(prepare() && !prepare());
    assert(outgoing->children.size() == 2 && outgoing->children.back()->name == Window::marker);
    for (const auto& slot : plan.layout.slots) if (slot.active) {
        const auto& group = outgoing->children.back();
        assert(std::ranges::count_if(group->children, [&](const auto& leaf) {
            return leaf->name == slot.node && leaf->parent == group.get() && leaf->children.empty();
        }) == 1);
    }
    assert(!window.retire(1, now + std::chrono::seconds(4), outgoing.get()));
    assert(window.retire(1, now + std::chrono::seconds(4), incoming.get()));
    assert(!window.active() && incoming->children.empty());
    assert(prepare() && window.retire(2, now, outgoing.get()));
    assert(prepare() && window.retire(1, now, nullptr));
    assert(prepare() && window.retire(1, now + std::chrono::seconds(10), outgoing.get()));
    assert(prepare() && !window.retire(1, now + std::chrono::seconds(12), outgoing.get(), true));
    assert(!window.retire(1, now + std::chrono::seconds(15), outgoing.get()));
    assert(window.retire(1, now + std::chrono::seconds(15), incoming.get(), true));
    assert(prepare() && window.retire(0, now, outgoing.get(), true));
    assert(outgoing->children.size() == 1 && outgoing->children.front() == sibling);
    assert(prepare());
    auto moved = outgoing->children.back();
    outgoing->DetachChild(moved.get());
    incoming->AttachChild(moved.get(), false);
    assert(window.retire(1, now, outgoing.get()) && moved->parent == incoming.get());
}

int main(int argc, char** argv) {
    const bool scaled = argc == 4 && std::string_view(argv[3]) == "scaled";
    if (argc == 3 || scaled) {
        const auto& plan = ContactPlan(std::string_view(argv[2]) == "female", std::string_view(argv[1]) == "player");
        const auto& pose = plan.pose;
        std::cout << std::setprecision(10);
        for (std::size_t i = 0; i < pose.frames.size(); ++i) {
            const auto& frame = pose.frames[i];
            std::cout << pose.bones[i] << '\t' << frame.shape << '\t' << frame.index << '\t' << frame.name << '\n';
        }
        std::cout << "READY" << std::endl;
        double weight;
        while (std::cin >> weight) {
            std::vector<double> values(pose.morphs.size());
            for (auto& v : values) if (!(std::cin >> v)) return 2;
            std::vector<PoseAffine> world(pose.frames.size()), local;
            std::vector<double> scales;
            for (auto& transform : world) {
                for (auto& v : transform) if (!(std::cin >> v)) return 3;
                local.push_back(InvertPoseAffine(transform));
                // Authored rest frames are uniform. Live samples include the engine scalar.
                auto scale = std::hypot(transform[0], transform[4], transform[8]);
                if (scaled && !(std::cin >> scale)) return 4;
                scales.push_back(scale);
            }
            const auto rows = plan.evaluate(world, local, scales, weight, values);
            for (std::size_t i = 0; i < rows.size(); ++i) {
                auto slot = pose.slotIndexes[i];
                const auto& r = rows[i];
                std::cout << slot << ' ' << plan.layout.slots[slot].node;
                for (double xyz : r.p1) std::cout << ' ' << xyz;
                for (double xyz : r.p2) std::cout << ' ' << xyz;
                std::cout << ' ' << r.radius << '\n';
            }
            std::cout << "END" << std::endl;
        }
        return std::cin.eof() ? 0 : 4;
    }
    using claw::vr::ContactBatch;
    ContactBatch wave(3);
    wave.finish(1, ContactBatch::confirmed);
    wave.finish(1, ContactBatch::declined);
    wave.finish(0, ContactBatch::declined);
    assert(wave.collect().empty());
    wave.finish(2, ContactBatch::unknown);
    assert((wave.collect() == std::vector<std::int32_t>{0, 1, -1}));
    using Transfer = claw::vr::ContactTransfer;
    using Mode = Transfer::Mode;
    Transfer::Mask all{}, some{};
    all.fill(true);
    some[0] = some[43] = some[127] = true;
    Transfer::Mask selected{};
    assert(Transfer::selectChanges(std::array{0, 43, 127}, all, selected) && selected == some);
    assert(!Transfer::selectChanges({}, all, selected));
    assert(!Transfer::selectChanges(std::array{0, 128}, all, selected));
    assert(!Transfer::selectChanges(std::array{-1, 0}, all, selected));
    assert(!Transfer::selectChanges(std::array{2, 2}, all, selected));
    assert(!Transfer::selectChanges(std::array{2, 1}, all, selected));
    assert(!Transfer::selectChanges(std::array{0, 3}, some, selected));
    assert(selected == some);
    std::array<std::int32_t, Transfer::slots> every;
    for (int i = 0; i < 128; ++i) every[i] = i;
    assert(Transfer::selectChanges(every, all, selected) && selected == all);
    const auto reply = [](Transfer& t, int value, bool current = true) {
        t.accept(std::vector<std::int32_t>(t.group().size(), value),
                 current ? Permission::advance : Permission::revoked);
    };
    Transfer fresh(1, 1, 1, Mode::full, {}, all);
    for (int lane = 0; lane < 4; ++lane) {
        assert(fresh.group().size() == 32 && fresh.group()[0] == lane && !fresh.append());
        reply(fresh, ContactBatch::declined);
        assert(fresh.append());
        reply(fresh, ContactBatch::confirmed);
    }
    assert(fresh.ledger == all && fresh.output() == std::vector<std::int32_t>{1});
    Transfer delta(2, 1, 2, Mode::delta, all, some);
    while (!delta.done()) reply(delta, ContactBatch::confirmed);
    assert(delta.ledger == all && delta.output() == std::vector<std::int32_t>{2});
    Transfer absent(3, 2, 0, Mode::remove, all, all);
    reply(absent, ContactBatch::declined);
    assert(absent.failed && absent.ledger == all && absent.output().size() == 128);
    Transfer renewed(4, 3, 3, Mode::full, some, some);
    reply(renewed, ContactBatch::declined);
    assert(renewed.ledger == some && renewed.append());
    reply(renewed, ContactBatch::confirmed);
    assert(!renewed.append() && renewed.group()[0] == 0);
    reply(renewed, ContactBatch::confirmed);
    assert(!renewed.ledger[0] && renewed.append());
    reply(renewed, ContactBatch::confirmed);
    assert(renewed.ledger == some && renewed.group().size() == 2);
    reply(renewed, ContactBatch::confirmed);
    reply(renewed, ContactBatch::confirmed);
    assert(renewed.ledger == some && renewed.done() && !renewed.failed);
    Transfer lost(5, 4, 4, Mode::full, {}, some);
    reply(lost, ContactBatch::declined);
    reply(lost, ContactBatch::unknown);
    assert(lost.failed && lost.ledger[0]);
    assert(lost.failure == "missing" && lost.operation() == "attach" && lost.failedSlot == 0);
    // A VM error, a definite false and a lost callback are different. Even
    // after the first error, every other reply still matters for cleanup.
    for (const auto error : {ContactBatch::invalidReply, ContactBatch::dispatchFailed, ContactBatch::sendError}) {
        Transfer mixed(8, 4, 4, Mode::full, {}, all);
        reply(mixed, ContactBatch::declined);
        std::vector<std::int32_t> values(mixed.group().size(), ContactBatch::confirmed);
        values[1] = error;
        values[2] = ContactBatch::declined;
        mixed.accept(values, Permission::advance);
        assert(mixed.done() && mixed.failure == ContactBatch::failure(error) && mixed.failedSlot == 4);
        assert(mixed.ledger[0] && mixed.ledger[4] && !mixed.ledger[8] && mixed.ledger[124]);
        assert(mixed.output().size() == Transfer::slots);
    }
    Transfer denied(9, 4, 4, Mode::full, {}, all);
    reply(denied, ContactBatch::declined);
    auto now = Transfer::Clock::time_point{};
    for (int delay : {125, 250, 500, 1000}) {
        denied.accept(std::vector<std::int32_t>(denied.group().size(), 0), Permission::advance, now);
        assert(denied.output().empty() && denied.append() && denied.group().size() == 1);
        assert(denied.group().front() == 0 && denied.ledger == Transfer::Mask{});
        now += std::chrono::milliseconds(delay);
        assert(denied.waiting(now - std::chrono::milliseconds(1)));
        assert(!denied.waiting(now));
    }
    reply(denied, ContactBatch::declined); // Never report success on an unavailable receiver.
    assert(denied.failed && denied.failure == "declined" && denied.ledger == Transfer::Mask{});
    Transfer priority(15, 4, 5, Mode::full, {}, all, 120);
    assert(priority.group().size() == 1 && priority.group()[0] == 120 && !priority.append());
    reply(priority, 0);
    assert(priority.append() && priority.group().size() == 1 && priority.group()[0] == 120);
    reply(priority, 1);
    assert(priority.ledger[120] && !priority.append() && priority.group().size() == 31);
    while (!priority.done()) {
        for (auto i : priority.group()) assert(i != 120);
        reply(priority, priority.append() ? 1 : 0);
    }
    assert(priority.ledger == all && priority.output() == std::vector<std::int32_t>{1});
    for (const int hint : {-1, 120, 128}) {
        Transfer inactive(16, 4, 5, Mode::full, {}, some, hint);
        assert(inactive.group().size() == 1 && inactive.group()[0] == 0);
        Transfer saved(17, 4, 5, Mode::full, all, all, hint);
        assert(saved.group().size() == ContactBatch::capacity);
    }
    Transfer bounded(10, 4, 4, Mode::full, {}, all);
    reply(bounded, 0);
    bounded.accept(std::vector<std::int32_t>(32, 0), Permission::advance, now);
    for (int i = 0; i < 80; ++i) assert(bounded.waiting(now));
    assert(!bounded.waiting(now));
    bounded.fail("revoked");
    assert(bounded.done() && bounded.ledger == Transfer::Mask{});
    Transfer partial(11, 4, 4, Mode::full, {}, all);
    reply(partial, 0);
    std::array<std::int32_t, 32> mixed;
    mixed.fill(1);
    mixed[1] = mixed[8] = mixed[30] = 0;
    partial.accept(mixed, Permission::advance, now);
    assert(partial.waiting(now) && !partial.waiting(now + std::chrono::milliseconds(125)));
    assert(partial.group().size() == 1 && partial.group()[0] == 4 && partial.append());
    reply(partial, 1);
    assert(partial.group().size() == 2 && partial.group()[0] == 32 && partial.group()[1] == 120 && partial.append());
    partial.accept(std::array{1, ContactBatch::unknown}, Permission::advance);
    assert(partial.failed && partial.failure == "missing" && partial.failedSlot == 120);
    assert(partial.ledger[0] && partial.ledger[4] && partial.ledger[32] && partial.ledger[120]);
    Transfer replaced(12, 4, 4, Mode::full, all, all);
    reply(replaced, 1);
    reply(replaced, 0);
    assert(replaced.failed && replaced.retryCount() == 0 && !replaced.ledger[0] && replaced.ledger[1]);
    Transfer changed(13, 4, 4, Mode::delta, all, some);
    reply(changed, 1);
    reply(changed, 0);
    assert(changed.failed && changed.retryCount() == 0);
    Transfer stale(6, 5, 5, Mode::delta, all, some);
    reply(stale, ContactBatch::confirmed, false);
    assert(stale.failed && stale.ledger == all);
    assert(stale.failure == "revoked" && stale.operation() == "detach");
    Transfer hiding(18, 6, 5, Mode::delta, all, some);
    hiding.accept(std::array{1}, Permission::settle);
    assert(hiding.failure == "hidden" && !hiding.ledger[0] && hiding.ledger[43] && hiding.ledger[127]);
    Transfer uncertain(19, 6, 5, Mode::delta, all, some);
    uncertain.accept(std::array{ContactBatch::unknown}, Permission::settle);
    assert(uncertain.failed && uncertain.ledger == all);
    Transfer removed(7, 6, 0, Mode::remove, some, some);
    while (!removed.done()) reply(removed, ContactBatch::confirmed);
    assert(removed.ledger == Transfer::Mask{} && removed.output() == std::vector<std::int32_t>{3});
    for (bool player : {false, true}) for (bool female : {false, true}) {
        const auto& p = ContactPlan(female, player);
        std::vector<std::string> receivers;
        std::vector<bool> reservations;
        for (const auto& entry : p.layout.slots) {
            receivers.emplace_back(entry.active ? entry.node : "");
            reservations.push_back(entry.active);
        }
        const auto& layout = p.layout.slots;
        if (player) {
            checkTransition(p);
            // In a real return to human form, the first two groups detached
            // before the wolf graph disappeared, leaving 48 out of 95.
            const std::string blank;
            const std::string* missing = nullptr;
            const auto has = [](auto* root, const auto& node) { return *root == node; };
            assert(!claw::vr::receiversAbsent(layout, missing, &blank, has));
            assert(claw::vr::receiversAbsent(layout, &blank, missing, has));
            assert(claw::vr::receiversAbsent(layout, &blank, &blank, has));
            for (const auto& receiver : receivers) if (!receiver.empty()) {
                assert(!claw::vr::receiversAbsent(layout, &receiver, &blank, has));
                assert(!claw::vr::receiversAbsent(layout, &blank, &receiver, has));
            }
        }
        const auto map = Transfer::readMap(layout, receivers, reservations);
        assert(map && map->complete);
        assert(std::equal(reservations.begin(), reservations.end(), map->accepted.begin()));
        checkRefusals(map->accepted);
        checkInterruptedGroups(map->accepted);
        if (player) {
            checkReloadedReservations(map->accepted, female);
            checkReloadedRefusals(map->accepted);
        }
        // A real player transformation declined every initial append (27
        // slots). Exercise each layout and split a cold start from a reset.
        Transfer early(14, 6, 1, Mode::full, {}, map->accepted);
        if (player && female) assert(early.group().size() == 27 && early.group().front() == 0);
        reply(early, 0);
        early.accept(std::vector<std::int32_t>(early.group().size(), 0), Permission::advance, now);
        assert(early.waiting(now) && early.ledger == Transfer::Mask{} && early.output().empty());
        assert(!early.waiting(now + std::chrono::seconds(1)));
        assert(early.group().size() == 1 && early.append());
        Transfer::Mask installed{};
        while (!early.done()) {
            assert(!early.group().empty() && early.group().size() <= ContactBatch::capacity);
            for (auto i : early.group()) {
                assert(map->accepted[i] && !installed[i]);
                installed[i] = early.append();
            }
            reply(early, early.append() ? 1 : 0);
        }
        assert(early.output() == std::vector<std::int32_t>{1} && installed == map->accepted && early.ledger == installed);
        if (player) {
            assert(!Transfer::readMap(ContactPlan(!female, true).layout.slots, receivers, reservations));
            assert(!Transfer::readMap(ContactPlan(female, false).layout.slots, receivers, reservations));
            reservations.at(20) = true;
            assert(!Transfer::readMap(layout, receivers, reservations));
            reservations.at(20) = false;
            receivers.at(20) = "unowned";
            assert(!Transfer::readMap(layout, receivers, reservations));
            receivers.at(20).clear();
        }
        const auto index = p.pose.slotIndexes.front();
        reservations.at(index) = false;
        const auto partial = Transfer::readMap(layout, receivers, reservations);
        assert(partial && !partial->complete && !partial->accepted[index]);
        receivers.at(index) += "stale";
        assert(!Transfer::readMap(layout, receivers, reservations));
        receivers.at(index) = layout.at(index).node;
        reservations.pop_back();
        assert(!Transfer::readMap(layout, receivers, reservations));
        receivers.pop_back();
        assert(!Transfer::readMap(layout, receivers, reservations));
        assert(p.pose.slotIndexes.size() == (player ? (female ? 108 : 95) : (female ? 128 : 120)));
        assert(p.layout.slots[20].active == !player && p.layout.slots[88].active == !player);
        assert(p.layout.slots[120].active == female);
        std::vector<PoseAffine> skin(p.pose.frames.size(), unit), local = skin;
        std::vector<double> values(p.pose.morphs.size());
        std::vector<double> scales(skin.size(), 1.);
        const auto baseline = p.evaluate(skin, local, scales, .5, values);
        const auto slot = std::ranges::find(p.pose.slotIndexes, 108) - p.pose.slotIndexes.begin();
        const auto owner = p.pose.model.regions[slot].owner;
        scales[owner] = 0.;
        try { p.evaluate(skin, local, scales, .5, values); assert(false); }
        catch (const std::invalid_argument&) {}
        scales[owner] = 1.;
        // A retained local capsule can be too small after the engine applies
        // a slightly non-orthogonal matrix and a separate scalar to its radius.
        skin[owner][0] = skin[owner][5] = skin[owner][10] = 1.00015;
        local[owner] = InvertPoseAffine(skin[owner]);
        const auto fitted = p.evaluate(skin, local, scales, .5, values);
        auto stale = fitted;
        stale[slot].radius /= 1.00015;
        const auto reused = p.evaluate(skin, local, scales, .5, values, stale);
        std::vector<Vec3> points(p.pose.model.vertices.size());
        p.fitter.skin(skin, .5, values, points);
        const auto& region = p.pose.model.regions[slot];
        for (const auto* bank : {&fitted, &reused}) {
            const auto& row = (*bank)[slot];
            const Capsule world{TransformPosePoint(skin[owner], row.p1), TransformPosePoint(skin[owner], row.p2),
                row.radius * scales[owner]};
            for (auto index : p.pose.model.slotPoints.subspan(region.first, region.count))
                assert(CapsuleDistance(points[index], world) <= 0.);
        }
        skin[owner] = local[owner] = unit;
        skin[owner][3] += 10;
        local[owner][3] -= 10;
        const auto shifted = p.evaluate(skin, local, scales, .5, values);
        assert(std::abs(shifted[slot].p1[0] - baseline[slot].p1[0] + 10) < .0001);
        assert(shifted[0] == baseline[0]);
        for (std::size_t i = 0; i < skin.size(); ++i) {
            skin[i][3] = 10;
            local[i][3] = -10;
        }
        const auto together = p.evaluate(skin, local, scales, .5, values);
        assert(std::abs(together[slot].p1[0] - baseline[slot].p1[0]) < .0001);
        if (!player) assert(baseline[20].p1 == baseline[20].p2);
        values[0] = 1.1;
        try { p.evaluate(skin, local, scales, .5, values); assert(false); }
        catch (const std::invalid_argument&) {}
    }
}
