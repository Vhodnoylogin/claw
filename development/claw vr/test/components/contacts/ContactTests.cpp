#include "VRContacts.h"
#include "ContactBatch.h"
#include <cassert>
#include <iomanip>
#include <iostream>
using namespace claw::physics;

constexpr PoseAffine unit{1,0,0,0, 0,1,0,0, 0,0,1,0};

// The external MorphBench check supplies an independent set of rest frames or
// a captured game snapshot. Owner matrices are inverted here, just as in game.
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
        t.accept(std::vector<std::int32_t>(t.group().size(), value), current);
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
    Transfer stale(6, 5, 5, Mode::delta, all, some);
    reply(stale, ContactBatch::confirmed, false);
    assert(stale.failed && stale.ledger == all);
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
        const auto map = Transfer::readMap(layout, receivers, reservations);
        assert(map && map->complete);
        assert(std::equal(reservations.begin(), reservations.end(), map->accepted.begin()));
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
