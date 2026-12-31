#include "claw/PhysicsAuthority.h"
#include "claw/PhysicsContactRoute.h"
#include "claw/PhysicsObserver.h"
#include "claw/VRPlayerTemplate.h"
#include <string>
#undef NDEBUG
#include <array>
#include <cassert>
#include <iostream>
#include <limits>
#include <type_traits>
#include <utility>

using namespace claw;
namespace {
constexpr ContactArmorForms equipped{0x12000801, 0x12000800};
constexpr ContactArmorForms foreign{0x13000801, 0x13000800};
constexpr ContactArmorForms light{0xFE002801, 0xFE002800};
static_assert(contactRoute(stockContactForms, std::nullopt, false, false, "", false) == PhysicsContactRoute::stock);
static_assert(contactRoute(equipped, equipped, true, true, equippedContactModelPath(false), false) == PhysicsContactRoute::equipped);
static_assert(contactRoute(equipped, equipped, true, true, "actors/werewolfbeast/claw/firstperson/female/earworldtrial.nif", true)
              == PhysicsContactRoute::equipped);
static_assert(!contactRoute(equipped, foreign, true, true, equippedContactModelPath(false), false));
static_assert(!contactRoute(equipped, std::nullopt, true, true, equippedContactModelPath(false), false));
static_assert(!contactRoute(light, light, true, true, equippedContactModelPath(false), false));
static_assert(!contactRoute(equipped, equipped, false, true, equippedContactModelPath(false), false));
static_assert(!contactRoute(equipped, equipped, true, false, equippedContactModelPath(false), false));
static_assert(!contactRoute(equipped, equipped, true, true, equippedContactModelPath(false), true));
static_assert(!contactRoute(equipped, equipped, true, true, R"(Actors\WerewolfBeast\CLAW\FirstPerson\male\Body_1.nif)", false));
static_assert(equippedWorldMarker(false) == "CLAW_VR_DISPATCH_PROBE_W_M");
static_assert(equippedWorldMarker(true) == "CLAW_VR_DISPATCH_PROBE_W_F");

struct AliasRouteFixture {
    std::array<PhysicsAliasShapeObservation, 22> storage;
    PhysicsAliasObservation observation;

    explicit AliasRouteFixture(bool female) : storage{}, observation{
        0x14, 7, 0xCDD84, true, true, true, true, true, {}, playerAliasContactPins(female)} {
        std::size_t used{};
        for (const auto& shape : playerAliasContactShapes) {
            const auto extent = female ? shape.female : shape.male;
            if (extent.vertices) storage[used++] = {shape.name, playerAliasContactTri(female), extent, shape.visible};
        }
        observation.shapes = std::span(storage).first(used);
    }
};

void transientPlayerScanCannotGrantContactsOrPermanentlyDisableAValidModel() {
    using enum PhysicsAliasAdmission;
    for (bool female : {false, true}) {
        AliasRouteFixture fixture{female};
        PhysicsAliasRecheck check;
        auto scan = [&](bool previous, PhysicsAliasAdmission expected, bool suspended, bool journal = false) {
            const auto result = selectContactRoute(stockContactForms, std::nullopt, true, true, "",
                female, &fixture.observation, playerAliasContactModel);
            assert(result.aliasAdmission == expected);
            assert(result.route.has_value() == (expected == admitted));
            assert(check.suspend(result.aliasAdmission, previous, journal) == suspended);
        };
        const auto original = fixture.storage;
        scan(false, admitted, false);
        // The opener crosses a transition. No grant from a partial model,
        // from the fully culled interval, or from a partial reveal.
        fixture.storage[0].visible = false;
        scan(true, shapeMismatch, true);
        // Opening can span many scans without a fully culled sample. None may
        // admit a partial clone or count as a second post-menu observation.
        for (int i = 0; i < 12; ++i) scan(true, shapeMismatch, true, true);
        scan(true, shapeMismatch, true);
        fixture.storage = original;
        scan(true, admitted, false);
        for (auto& s : fixture.storage) s.visible = false;
        scan(true, hidden, true);
        scan(true, hidden, true);
        fixture.storage[0].visible = true;
        scan(true, shapeMismatch, true);
        fixture.storage = original;
        scan(true, admitted, false);
        // A fresh or consistently malformed clone remains a hard failure.
        fixture.storage[1].extent.vertices++;
        scan(false, shapeMismatch, false);
        scan(false, shapeMismatch, false, true);
        scan(true, shapeMismatch, true, true);
        scan(true, shapeMismatch, true);
        scan(true, shapeMismatch, false);
        for (auto result : {actorOrRouteMismatch, assetMismatch, evaluatorUnavailable, evaluatorMismatch, unobserved}) {
            PhysicsAliasRecheck fresh;
            assert(fresh.suspend(shapeMismatch, true, false));
            assert(!fresh.suspend(result, true, true));
            assert(!fresh.suspend(result, true, false));
        }
    }
}

void fixedProfileAliasRequiresExactOwnRouteAndEvaluator() {
    for (bool female : {false, true}) {
        AliasRouteFixture fixture{female};
        assert(fixture.observation.shapes.size() == (female ? 21U : 22U));
        const auto stockWorldPath = female ? R"(Actors\WerewolfBeast\Character Assets\FemaleBodyWereWolf_1.NIF)" :
                                             R"(Actors\WerewolfBeast\Character Assets\MaleBodyWereWolf_1.NIF)";
        constexpr std::string_view observedTri = "actors/werewolfbeast/claw/firstperson/FEMALE/BODY.TRI";
        fixture.storage[0].name = "BODY";
        if (female) fixture.storage[0].bodyTri = observedTri;
        std::swap(fixture.storage[0], fixture.storage[1]);
        const auto unavailable = selectContactRoute(stockContactForms, std::nullopt, true, true, stockWorldPath,
                                                     female, &fixture.observation);
        assert(!unavailable.route && unavailable.aliasAdmission == PhysicsAliasAdmission::evaluatorUnavailable);
        const auto wrongEvaluator = selectContactRoute(stockContactForms, std::nullopt, true, true, stockWorldPath,
                                                        female, &fixture.observation, "another-model");
        assert(!wrongEvaluator.route && wrongEvaluator.aliasAdmission == PhysicsAliasAdmission::evaluatorMismatch);
        const auto ready = selectContactRoute(stockContactForms, std::nullopt, true, true, stockWorldPath,
                                               female, &fixture.observation, playerAliasContactModel);
        assert(ready.route == PhysicsContactRoute::playerAlias && ready.aliasAdmission == PhysicsAliasAdmission::admitted);
        // Journal/Menu can hide the entire active clone without replacing
        // any geometry. A hidden model has no route. Only exact reappearance
        // can produce a new grant.
        const auto visible = fixture.storage;
        const auto decide = [&] {
            return selectContactRoute(stockContactForms, std::nullopt, true, true, stockWorldPath,
                                      female, &fixture.observation, playerAliasContactModel);
        };
        for (auto& shape : fixture.storage) shape.visible = false;
        const auto hidden = decide();
        assert(!hidden.route && hidden.aliasAdmission == PhysicsAliasAdmission::hidden);
        fixture.storage[0].visible = true;
        assert(decide().aliasAdmission == PhysicsAliasAdmission::shapeMismatch);
        fixture.storage[0].visible.reset();
        assert(decide().aliasAdmission == PhysicsAliasAdmission::shapeMismatch);
        fixture.storage[0].visible = false;
        ++fixture.storage[0].extent.vertices;
        assert(decide().aliasAdmission == PhysicsAliasAdmission::shapeMismatch);
        fixture.storage[0].extent = visible[0].extent;
        fixture.storage[0].bodyTri = "other.tri";
        assert(decide().aliasAdmission == PhysicsAliasAdmission::shapeMismatch);
        fixture.storage = visible;
        assert(decide().route == PhysicsContactRoute::playerAlias);
        assert(!selectContactRoute(stockContactForms, std::nullopt, false, true, stockWorldPath,
                                   female, &fixture.observation, playerAliasContactModel).route);
        assert(!selectContactRoute(stockContactForms, std::nullopt, true, false, stockWorldPath,
                                   female, &fixture.observation, playerAliasContactModel).route);
        assert(!selectContactRoute(equipped, equipped, true, true, equippedContactModelPath(female),
                                   female, &fixture.observation, playerAliasContactModel).route);
        // An alias build cannot change previous NPC/SE or equipped selections by its presence alone.
        const auto stock = selectContactRoute(stockContactForms, std::nullopt, true, true, stockWorldPath,
                                               female, nullptr, playerAliasContactModel);
        assert(stock.route == PhysicsContactRoute::stock && stock.aliasAdmission == PhysicsAliasAdmission::unobserved);
        const auto ordinary = selectContactRoute(equipped, equipped, true, true, equippedContactModelPath(female),
                                                  female, nullptr, playerAliasContactModel);
        assert(ordinary.route == PhysicsContactRoute::equipped);
    }
}

void fixedProfileAliasRejectsPartialOrForeignEvidence() {
    AliasRouteFixture fixture{true};
    auto& observation = fixture.observation;
    const auto status = [&] { return admitPlayerAliasContact(true, observation, playerAliasContactModel); };
    const auto original = observation;
    const auto body = fixture.storage[0];
    for (auto member : {&PhysicsAliasObservation::vrRuntime, &PhysicsAliasObservation::completeActiveClone,
                        &PhysicsAliasObservation::worldCloneAttached, &PhysicsAliasObservation::distinctViewRoots,
                        &PhysicsAliasObservation::alternateBodyEmpty}) {
        observation.*member = false;
        assert(status() == PhysicsAliasAdmission::actorOrRouteMismatch);
        observation = original;
    }
    observation.player = 0xFF000800;
    assert(status() == PhysicsAliasAdmission::actorOrRouteMismatch);
    observation = original;
    for (auto member : {&PhysicsAliasAssetPins::lowNif, &PhysicsAliasAssetPins::highNif,
                        &PhysicsAliasAssetPins::legacyNif, &PhysicsAliasAssetPins::tri}) {
        observation.assets.*member = "wrong-digest";
        assert(status() == PhysicsAliasAdmission::assetMismatch);
        observation = original;
    }
    for (std::string_view path : {R"(Actors\WerewolfBeast\Character Assets\FemaleBodyWereWolf.tri)",
                                  R"(Actors\WerewolfBeast\CLAW\FirstPerson\male\Body.tri)",
                                  R"(Actors\WerewolfBeast\CLAW\FirstPerson\female\Other.tri)"}) {
        fixture.storage[0].bodyTri = path;
        assert(status() == PhysicsAliasAdmission::shapeMismatch);
    }
    fixture.storage[0] = fixture.storage[1];
    fixture.storage[0].name = "BoDy_CLaWChest";
    assert(status() == PhysicsAliasAdmission::shapeMismatch);
    fixture.storage[0] = body;
    fixture.storage[0].name = "ExtraSkin";
    assert(status() == PhysicsAliasAdmission::shapeMismatch);
    fixture.storage[0] = body;
    fixture.storage[0].visible = std::nullopt;
    assert(status() == PhysicsAliasAdmission::shapeMismatch);
    fixture.storage[0] = body;
    fixture.storage[0].extent.vertices = 0;
    assert(status() == PhysicsAliasAdmission::shapeMismatch);
    fixture.storage[0] = body;
    fixture.storage[0].extent.bones = 64;
    assert(status() == PhysicsAliasAdmission::shapeMismatch);
    fixture.storage[0] = body;
    observation.shapes = observation.shapes.first(20);
    assert(status() == PhysicsAliasAdmission::shapeMismatch);

    AliasRouteFixture male{false};
    male.observation.assets = playerAliasContactPins(true);
    assert(admitPlayerAliasContact(true, male.observation, playerAliasContactModel) == PhysicsAliasAdmission::shapeMismatch);
    const auto head = std::ranges::find(male.storage, "head", &PhysicsAliasShapeObservation::name);
    assert(head != male.storage.end() && head->visible == false);
    head->visible = true;
    male.observation.assets = playerAliasContactPins(false);
    assert(admitPlayerAliasContact(false, male.observation, playerAliasContactModel) == PhysicsAliasAdmission::shapeMismatch);
}

constexpr PhysicsOwner owner{10, 20};
constexpr PhysicsBodyStamp beastA = [] {
    PhysicsBodyStamp stamp{30, 100, 0, true, true};
    for (std::size_t slot = 0; slot < stamp.partClones.size(); ++slot) stamp.partClones[slot] = 1000 + slot;
    return stamp;
}();
constexpr PhysicsBodyStamp beastB = [] { auto stamp = beastA; stamp.root = 200; return stamp; }();
PhysicsAuthority granted(PhysicsBodyStamp stamp = beastA) {
    PhysicsAuthority a{owner};
    auto ticket = a.admit(PhysicsAdmission::qualified, owner, 1);
    assert(ticket);
    a.observe(stamp); // First actual context is captured on the main task.
    assert(a.commit(*ticket, owner, 1));
    return a;
}
void rejectionSurvivesDroppedReceiptsAndLifecycle() {
    for (auto reason : {PhysicsRejection::domain, PhysicsRejection::weight, PhysicsRejection::model,
             PhysicsRejection::tokenLimit, PhysicsRejection::identity, PhysicsRejection::provider}) {
        auto a = granted();
        const auto old = a.revision();
        a.reject(reason); // No Host receipt/acknowledgment is needed for revocation.
        assert(!a.publishable(owner, old));
        assert(!a.admit(PhysicsAdmission::renewal, owner, 2));
        assert(!a.admit(PhysicsAdmission::initialPopulation, owner, 2));
        a.observe({31, 0, 0, false, false}); // Human + unloaded cannot overwrite a terminal reason.
        a.observe(beastB);
        assert(a.rejected() && !a.renewable(owner));
        const bool safeCleanup = reason != PhysicsRejection::identity && reason != PhysicsRejection::provider;
        assert(a.cleanupAllowed(owner) == safeCleanup);
        a.suspend(); a.forgetStamp(); // Alias release retains a cheap tombstone, not a graph.
        assert(a.rejected() && !a.stamp());
        assert(!a.admit(PhysicsAdmission::renewal, owner, 3));
        assert(!a.admit(PhysicsAdmission::initialPopulation, owner, 3));
        assert(a.cleanupAllowed(owner) == safeCleanup);
    }
}
void cleanupRevocationIsIndependentOfFirstTerminalReason() {
    for (auto unsafe : {PhysicsRejection::identity, PhysicsRejection::provider}) {
        auto a = granted(); a.reject(PhysicsRejection::domain);
        assert(a.cleanupAllowed(owner));
        a.reject(unsafe);
        a.observe({31, 0, 0, false, false}); a.observe(beastB);
        assert(!a.cleanupAllowed(owner));
        assert(a.condition() == (unsafe == PhysicsRejection::identity ? "identity" : "provider"));
        assert(!a.cleanupAllowed({11, 20}) && !a.cleanupAllowed({10, 21}));
    }
}
void pendingAndStaleAdmissionsCannotRestoreAuthority() {
    auto a = granted(); const auto published = a.revision();
    auto fresh = a.admit(PhysicsAdmission::qualified, owner, 2);
    assert(fresh && !a.publishable(owner, published) && a.cleanupAllowed(owner));
    assert(!a.admit(PhysicsAdmission::renewal, owner, 3));
    a.reject(PhysicsRejection::domain);
    assert(!a.commit(*fresh, owner, 2)); // Rejection after admission wins even with latest request/world unchanged.
    auto explicitAfterRejection = a.admit(PhysicsAdmission::qualified, owner, 4);
    assert(explicitAfterRejection && a.commit(*explicitAfterRejection, owner, 4));
    assert(a.renewable(owner)); // This is caller assertion, not a provider test.
    auto renewal = a.admit(PhysicsAdmission::renewal, owner, 5);
    assert(renewal && !a.commit(*renewal, {11, 20}, 5) && !a.commit(*renewal, owner, 6));
    a.suspend();
    assert(!a.commit(*renewal, owner, 5)); // Unregister cancels queued work.
    auto older = a.admit(PhysicsAdmission::qualified, owner, 6);
    auto newer = a.admit(PhysicsAdmission::qualified, owner, 7);
    assert(older && newer && !a.commit(*older, owner, 6));
    a.cancel(*older); // An old failure cannot cancel a later admitted task.
    assert(a.commit(*newer, owner, 7));
}
void observedContextChangesInvalidateTicketsAndOldSnapshots() {
    auto a = granted(); const auto previous = a.revision();
    auto renewal = a.admit(PhysicsAdmission::renewal, owner, 2);
    a.observe(beastB); a.observe(beastA);
    assert(renewal && !a.commit(*renewal, owner, 2));
    assert(a.condition() == "model" && !a.publishable(owner, previous));
    auto sex = granted(); sex.observe({30, 100, 1, true, true});
    assert(sex.condition() == "identity" && !sex.cleanupAllowed(owner));
    auto lifecycle = granted();
    auto old = lifecycle.admit(PhysicsAdmission::qualified, owner, 2);
    lifecycle.observe({31, 0, 0, false, false}); lifecycle.observe(beastB);
    assert(old && !lifecycle.commit(*old, owner, 2));
    assert(!lifecycle.rejected()); // Expected roots across human/unload remain renewable while the grant is retained.
    auto next = lifecycle.admit(PhysicsAdmission::renewal, owner, 3);
    assert(next && lifecycle.commit(*next, owner, 3));
}
void populationInitialIsNotAHiddenFreshQualification() {
    PhysicsAuthority a{owner};
    auto first = a.admit(PhysicsAdmission::initialPopulation, owner, 1);
    assert(first && !a.admit(PhysicsAdmission::initialPopulation, owner, 2));
    a.observe(beastA); assert(a.commit(*first, owner, 1));
    a.suspend(); a.forgetStamp(); // Empty ledger release frees the bounded root, but not history.
    assert(!a.admit(PhysicsAdmission::initialPopulation, owner, 3));
    assert(!a.admit(PhysicsAdmission::renewal, owner, 3));
    auto explicitGrant = a.admit(PhysicsAdmission::qualified, owner, 4);
    a.observe(beastB); assert(explicitGrant && a.commit(*explicitGrant, owner, 4));
}
void sameRootPartChangesRejectThePreviousResourceGrant() {
    static_assert(physicsBipedSlotCount == 42 && physicsBipedPartCount == 84);
    for (std::size_t slot = 0; slot < physicsBipedPartCount; ++slot) {
        for (unsigned mutation = 0; mutation < 5; ++mutation) {
            auto initial = beastA, changed = beastA;
            if (mutation == 0) changed.partClones[slot] += 10000; // Replacement.
            if (mutation == 1) changed.partClones[slot] = 0; // Removal.
            if (mutation == 2) initial.partClones[slot] = 0; // Delayed arrival.
            if (mutation == 3) { // Same clones moved within one ordered table.
                const auto other = (slot / physicsBipedSlotCount) * physicsBipedSlotCount +
                    (slot + 1) % physicsBipedSlotCount;
                std::swap(changed.partClones[slot], changed.partClones[other]);
            }
            if (mutation == 4) { // Same clones moved between current/buffered tables.
                const auto other = (slot + physicsBipedSlotCount) % physicsBipedPartCount;
                std::swap(changed.partClones[slot], changed.partClones[other]);
            }
            assert(initial.root == changed.root && initial != changed);
            auto a = granted(initial);
            auto unchangedActor = granted();
            const auto published = a.revision();
            const auto untouchedRevision = unchangedActor.revision();
            auto queued = a.admit(PhysicsAdmission::renewal, owner, 2);
            assert(queued);
            a.observe(changed);
            assert(a.condition() == "model" && !a.publishable(owner, published));
            assert(!a.commit(*queued, owner, 2));
            assert(!a.admit(PhysicsAdmission::renewal, owner, 3));
            assert(!a.admit(PhysicsAdmission::initialPopulation, owner, 3));
            assert(a.cleanupAllowed(owner)); // Existing own-capsule cleanup remains possible, never acknowledged here.
            a.observe(initial); // Restoring old pointers cannot silently renew rejected qualification.
            assert(a.condition() == "model" && !a.renewable(owner) && a.cleanupAllowed(owner));
            assert(unchangedActor.publishable(owner, untouchedRevision));
        }
    }
}
void partsChangingDuringFreshAdmissionInvalidateItsTicket() {
    auto a = granted();
    auto queued = a.admit(PhysicsAdmission::qualified, owner, 2);
    auto changed = beastA; changed.partClones.back() += 10000;
    a.observe(changed);
    assert(queued && !a.commit(*queued, owner, 2) && a.condition() == "model");
    const auto rejectedRevision = a.revision();
    a.observe(changed);
    assert(a.revision() == rejectedRevision && !a.renewable(owner));
    // A caller must establish fresh external resource/provider qualification.
    // This policy cannot retire any outstanding Papyrus cleanup ledger.
    auto fresh = a.admit(PhysicsAdmission::qualified, owner, 3);
    assert(fresh && a.commit(*fresh, owner, 3) && a.renewable(owner));
    assert(a.stamp()->partClones == changed.partClones);
}
void retiredAuthorityKeepsOnlyCheapRejectionHistory() {
    static_assert(!std::is_copy_constructible_v<PhysicsAuthority> && std::is_nothrow_move_constructible_v<PhysicsAuthority>);
    PhysicsAuthority virgin{owner};
    assert(!virgin.stamp());
    auto active = granted();
    const auto* stamp = active.stamp();
    assert(stamp);
    active.observe(beastA);
    assert(active.stamp() == stamp); // A stable sample does not allocate another stamp.
    auto moved = std::move(active); // State insertion/assignment transfers the existing pure stamp allocation.
    assert(!active.stamp() && moved.stamp() == stamp);
    moved.reject(PhysicsRejection::model);
    moved.suspend(); moved.forgetStamp();
    assert(!moved.stamp() && moved.condition() == "model" && moved.cleanupAllowed(owner));
    assert(!moved.admit(PhysicsAdmission::renewal, owner, 2));
    assert(!moved.admit(PhysicsAdmission::initialPopulation, owner, 2));
}
void finiteObservationPathIsUnchanged() {
    auto a = granted(); PhysicsObservation observation;
    const std::vector<float> values{-2, -0.0F, 0, 2, std::numeric_limits<float>::max()};
    assert(validPhysicsValues(values) && a.publishable(owner, a.revision()));
    assert(!observation.observe(100, values, 0.5F));
    assert(observation.observe(100, values, 0.5F));
    assert(observation.published == values && observation.publishedWeight == 0.5F);
    const auto revision = a.revision();
    a.observe(beastA); // In-place morph deformation preserves actual part identities.
    assert(a.revision() == revision && a.publishable(owner, revision));
    assert(!observation.observe(100, std::vector<float>{.2F, .3F}, .7F));
    assert(observation.observe(100, std::vector<float>{.2F, .3F}, .7F));
    a.observe(beastA);
    assert(a.revision() == revision && a.publishable(owner, revision));
}
}
int main() {
    {
        PhysicsBodyStamp human{30, 100, 0, false, true};
        auto a = granted(human);
        const auto old = a.revision();
        assert(!a.reselectHumanSex({10, 21}, 1));
        assert(!a.reselectHumanSex(owner, -1));
        assert(!a.reselectHumanSex(owner, 0));
        assert(a.reselectHumanSex(owner, 1));
        assert(!a.publishable(owner, old));
        human.sex = 1;
        a.observe(human);
        assert(a.renewable(owner));
        assert(a.reselectHumanSex(owner, 0));
        assert(a.admit(PhysicsAdmission::renewal, owner, 2));
        assert(!a.reselectHumanSex(owner, 1));
        a.reject(PhysicsRejection::identity);
        assert(!a.reselectHumanSex(owner, 1));
        assert(!granted().reselectHumanSex(owner, 1));
    }
    {
        using namespace claw::vr;
        std::array<std::string, templateSize> labels{};
        std::array<TemplateShape, templateSize> rows{};
        std::size_t n{};
        for (const bool female : {false, true}) for (const auto& row : playerAliasContactShapes) {
            if (!(female ? row.female : row.male).vertices) continue;
            labels[n] = std::string(female ? "CLAW_F_" : "CLAW_M_") + std::string(row.name);
            rows[n] = {labels[n], playerAliasContactTri(female)};
            ++n;
        }
        assert(n == templateSize);
        std::ranges::reverse(rows);
        for (const bool female : {false, true}) {
            auto result = selectPlayerShapes(female, rows);
            assert(result);
            std::size_t kept{}, visible{};
            for (std::size_t i = 0; i < n; ++i) {
                assert((*result)[i].keep == rows[i].name.starts_with(female ? "CLAW_F_" : "CLAW_M_"));
                if ((*result)[i].keep) {
                    ++kept;
                    visible += (*result)[i].visible;
                    assert((*result)[i].name == rows[i].name.substr(7));
                }
            }
            assert(kept == (female ? 21u : 22u) && visible == 10);
            assert(!selectPlayerShapes(female, std::span(rows).first(n-1)));
            auto bad = rows;
            bad[1] = bad[0];
            assert(!selectPlayerShapes(female, bad));
            bad = rows;
            bad[0].tri = playerAliasContactTri(false);
            assert(!selectPlayerShapes(female, bad));
            bad = rows;
            bad[0].name = "CLAW_F_genitals";
            assert(!selectPlayerShapes(female, bad));
        }
    }
    struct Section { unsigned vertices, triangles, strips; bool triList; };
    std::array sections{Section{0, 0, 0, true}, Section{1056, 704, 0, true}};
    assert(claw::indexedPhysicsTriangles(sections) == 704);
    sections[0].strips = 1;
    assert(!claw::indexedPhysicsTriangles(sections));
    sections[0] = {1, 0, 0, true};
    assert(!claw::indexedPhysicsTriangles(sections));
    sections[0] = {};
    sections[1].triList = false;
    assert(!claw::indexedPhysicsTriangles(sections));
    sections[1] = {};
    assert(!claw::indexedPhysicsTriangles(sections));
    transientPlayerScanCannotGrantContactsOrPermanentlyDisableAValidModel();
    fixedProfileAliasRequiresExactOwnRouteAndEvaluator();
    fixedProfileAliasRejectsPartialOrForeignEvidence();
    rejectionSurvivesDroppedReceiptsAndLifecycle(); cleanupRevocationIsIndependentOfFirstTerminalReason();
    pendingAndStaleAdmissionsCannotRestoreAuthority(); observedContextChangesInvalidateTicketsAndOldSnapshots();
    populationInitialIsNotAHiddenFreshQualification(); finiteObservationPathIsUnchanged();
    sameRootPartChangesRejectThePreviousResourceGrant(); partsChangingDuringFreshAdmissionInvalidateItsTicket();
    retiredAuthorityKeepsOnlyCheapRejectionHistory();
    std::cout << "Physics authority policy passed\n";
    std::cout << "Pure authority bytes=" << sizeof(PhysicsAuthority) << "; active body stamp bytes=" << sizeof(PhysicsBodyStamp) << '\n';
}
