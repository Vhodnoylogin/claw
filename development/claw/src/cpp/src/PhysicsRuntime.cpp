#include "PhysicsRuntime.h"
#include "ActorRuntime.h"
#include "MorphRuntime.h"
#include "Runtime.h"
#include "claw/PhysicsAliasAssets.h"
#include "claw/PhysicsObserver.h"
#include "claw/VRPlayerBodyRoute.h"
#if defined(CLAW_PHYSICS_MODEL_HEADER)
#include "claw/PhysicsFit.h"
#include CLAW_PHYSICS_MODEL_HEADER
#if defined(CLAW_VR_CONTACTS)
#include "VRContactAdapter.h"
#include "ReceiverTransition.h"
#if defined(CLAW_TRACE_VR_POSE_ACK)
#include "LiveTrace.h"
#endif
#endif
#endif
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <condition_variable>
#include <cstring>
#include <deque>
#include <exception>
#include <limits>
#include <map>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>
#if defined(CLAW_TRACE_VR_POSE_ACK)
#if !defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
#error VR pose ACK tracing requires the generated posed VR model.
#endif
#include "claw/Preset.h"
#include <iomanip>
#include <locale>
#include <sstream>
#endif

namespace claw::runtime {

namespace {
#if defined(CLAW_PHYSICS_MODEL_HEADER)
const claw::physics::Model& compiledPhysicsModel(bool female, claw::PhysicsContactRoute route = claw::PhysicsContactRoute::stock) {
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
    if (route == claw::PhysicsContactRoute::equipped) return claw::physics::CompiledEquippedVRContactModel(female);
#else
    (void)route;
#endif
#if defined(CLAW_VR_CONTACTS)
    return claw::physics::ContactPlan(female, route == claw::PhysicsContactRoute::playerAlias).layout;
#elif defined(CLAW_PHYSICS_RUNTIME_PROFILES)
    return claw::physics::CompiledModel(female, REL::Module::IsVR()
        ? claw::physics::ContactRuntimeEdition::vr : claw::physics::ContactRuntimeEdition::flat);
#else
    return claw::physics::CompiledModel(female);
#endif
}
#endif
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
const claw::physics::CompiledPosedVRSupport& compiledPhysicsPose(bool female, claw::PhysicsContactRoute route) {
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
    if (route == claw::PhysicsContactRoute::equipped) return claw::physics::CompiledEquippedVRPoseSupport(female);
#else
    (void)route;
#endif
#if defined(CLAW_VR_CONTACTS)
    return claw::physics::ContactPlan(female, route == claw::PhysicsContactRoute::playerAlias).pose;
#else
    return claw::physics::CompiledVRPoseSupport(female);
#endif
}

struct PhysicsPoseSample {
    std::vector<claw::physics::PoseAffine> world, worldToBone;
#if defined(CLAW_VR_CONTACTS)
    std::vector<double> scales;
#endif
#if defined(CLAW_TRACE_VR_POSE_ACK)
    std::array<float, 3> origin{};
#endif
    std::chrono::steady_clock::time_point captured;
};
#endif
#if defined(CLAW_TRACE_VR_POSE_ACK)
struct PhysicsPoseReceipt {
    PhysicsPoseSample pose;
    std::chrono::steady_clock::time_point computed, published, claimed{};
};
#endif
struct PhysicsBinding {
    RE::ActorHandle actor;
    RE::Actor* pointer{};
    std::uint64_t runtime{}, world{}, registration{};
    std::uint64_t authorityRevision{};
    std::int32_t generation{};
    std::vector<std::string> names;
    std::string model, evidence, condition;
    claw::PhysicsObservation observation;
    std::uint32_t snapshot{};
    std::uint32_t poseBaseSnapshot{};
    std::vector<std::int32_t> poseChangedSlots;
    bool female{}, ready{}, delivered{}, active{true};
#if defined(CLAW_PHYSICS_MODEL_HEADER)
    std::vector<claw::physics::Capsule> capsules;
    bool needsFit{}, fitPending{};
#endif
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    std::optional<claw::PhysicsContactRoute> poseRoute;
#if defined(CLAW_VR_CONTACTS)
    std::shared_ptr<claw::vr::ContactTransfer> transfer;
    claw::PhysicsAliasRecheck aliasRecheck;
    std::uint32_t contactFailures{};
    std::int32_t refusedSlot{-1};
#endif
    claw::physics::VRPoseOffer poseOffer;
    std::vector<claw::physics::Capsule> offeredCapsules;
#endif
#if defined(CLAW_TRACE_VR_POSE_ACK)
    std::optional<PhysicsPoseReceipt> poseReceipt;
#endif
};
std::map<RE::FormID, PhysicsBinding> physicsBindings;
bool physicsPopulationEnabled{};

std::map<RE::FormID, std::uint64_t> physicsPopulationBlocked;
std::map<RE::Actor*, std::uint64_t> physicsRegistrationRequests;
std::uint64_t nextPhysicsRegistration{1};
std::uint32_t nextPhysicsSnapshot{1};
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
struct PhysicsPoseGraph {
    claw::PhysicsContactRoute route{};
    RE::NiPointer<RE::NiAVObject> clone;
    RE::NiPointer<RE::NiAVObject> marker;
    std::vector<RE::NiPointer<RE::BSGeometry>> shapes;
    std::vector<RE::NiPointer<RE::NiSkinInstance>> skins;
    std::vector<RE::NiPointer<RE::NiSkinData>> binds;
    std::vector<RE::NiPointer<RE::NiSkinPartition>> partitions;
    std::vector<RE::NiPointer<RE::NiAVObject>> bones;
#if defined(CLAW_VR_CONTACTS)
    std::vector<const RE::NiTransform*> frames;
#endif
    bool operator==(const PhysicsPoseGraph&) const = default;
};

#endif
struct PhysicsRootLease {
    claw::PhysicsOwner owner;
    RE::Actor* actor{};
    RE::NiPointer<RE::NiAVObject> root;
    std::array<RE::NiPointer<RE::NiAVObject>, claw::physicsBipedPartCount> parts;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    PhysicsPoseGraph poseGraph;
#endif
};
// At most sixteen active/pending/cleanup contexts. No engine releases at DLL teardown.
auto& physicsRoots = *new std::map<RE::FormID, PhysicsRootLease>();
struct PhysicsFitWork;
#if defined(CLAW_PHYSICS_MODEL_HEADER)
struct PhysicsFitWork {
    RE::FormID id{}; // Numeric routing token; no engine object crosses to worker.
    std::uint64_t world{}, registration{};
    std::uintptr_t root{};
    std::int32_t generation{};
    bool female{};
    std::vector<float> values;
    float weight{};
    std::uint32_t observationSequence{};
    std::uint32_t poseBaseSnapshot{};
    claw::PhysicsContactRoute route{};
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    std::optional<PhysicsPoseSample> pose;
    std::vector<claw::physics::Capsule> acceptedPoseCapsules;
#endif
#if defined(CLAW_TRACE_VR_POSE_ACK)
    std::chrono::steady_clock::time_point computed{};
#endif
};
std::mutex physicsWorkMutex;
std::condition_variable_any physicsWorkReady;
std::deque<PhysicsFitWork> physicsWork;
#endif

const std::array<std::uint64_t, 2> physicsProcessNonce{newNamespace(), newNamespace()};
std::uint64_t physicsSessionRevision{1}, physicsSessionWorld{};
bool physicsSessionAuthorized{};
std::string physicsSessionToken() {
    if (!currentWorld().enabled || !physicsSessionRevision || !physicsSessionWorld || physicsSessionWorld != currentWorld().epoch) return {};
    return "CLAW.Physics.2/" + std::to_string(physicsProcessNonce[0]) + "/" +
        std::to_string(physicsProcessNonce[1]) + "/" + std::to_string(physicsSessionWorld) + "/" + std::to_string(physicsSessionRevision);
}
bool physicsSessionMatches(std::string_view expected) { return !expected.empty() && expected == physicsSessionToken(); }
claw::PhysicsOwner physicsOwner(const State& state) { return {currentWorld().epoch.load(), state.runtimeSerial}; }

#if defined(CLAW_VR_CONTACTS)
// Vanilla WerewolfChange (00092C48) applies this effect before changing
// race. Events publish only the world. The next main task verifies the
// optional contact session and the outgoing human skeleton independently.
class PlayerChange final : public RE::BSTEventSink<RE::TESMagicEffectApplyEvent> {
public:
    RE::BSEventNotifyControl ProcessEvent(const RE::TESMagicEffectApplyEvent* event,
            RE::BSTEventSource<RE::TESMagicEffectApplyEvent>*) override {
        if (event && event->magicEffect == 0x92C45 && event->target && event->target->formID == 0x14 &&
            event->caster == event->target && currentWorld().enabled)
            requested = currentWorld().epoch.load();
        return RE::BSEventNotifyControl::kContinue;
    }

    void tick() {
        if (!transition.active() && !requested.load(std::memory_order_relaxed)) return;
        const auto request = requested.exchange(0);
        const auto world = currentWorld().epoch.load();
        const bool enabled = currentWorld().enabled && physicsSessionAuthorized && physicsSessionWorld == world;
        auto* player = enabled ? RE::PlayerCharacter::GetSingleton() : nullptr;
        auto* body = player && player->Is3DLoaded() ? player->Get3D(false) : nullptr;
        const auto now = Clock::now();
        auto* ui = RE::UI::GetSingleton();
        const bool retired = transition.retire(world, now, body, ui && ui->GameIsPaused());
#if defined(CLAW_TRACE_VR_POSE_ACK)
        if (retired) SKSE::log::info("CLAW transition retired");
#endif
        if (retired || !request || request != world || transition.active() || !body || !body->AsNode() ||
            !player->loadedData || player->loadedData->data3D.get() != body ||
            !player->GetRace() || player->GetRace() == actors().beastRace() ||
            !player->GetRace()->HasKeywordString("ActorTypeNPC") || !claw::vr::providerAvailable()) return;
        const auto* base = player->GetActorBase();
        if (!base || (base->GetSex() != RE::SEX::kFemale && base->GetSex() != RE::SEX::kMale)) return;
        const auto& pose = compiledPhysicsPose(base->GetSex() == RE::SEX::kFemale, claw::PhysicsContactRoute::playerAlias);
        auto* hands = player->Get3D(true);
        const auto present = [&](std::string_view name) {
            const RE::BSFixedString key{name.data()};
            return body->GetObjectByName(key) || (hands && hands->GetObjectByName(key));
        };
        const auto create = [&](std::string_view name) {
            Pin node{RE::NiNode::Create()};
            if (node) {
                node->name = RE::BSFixedString{name.data()};
                node->local = RE::NiTransform{};
                node->world = body->world;
            }
            return node;
        };
        if (!transition.prepare(world, now, Pin{body->AsNode()}, pose, present, create)) {
            SKSE::log::warn("CLAW contact receiver names unavailable during player transformation");
        }
#if defined(CLAW_TRACE_VR_POSE_ACK)
        else SKSE::log::info("CLAW transition prepared");
#endif
    }

private:
    using Pin = RE::NiPointer<RE::NiNode>;
    using Clock = std::chrono::steady_clock;
    std::atomic_uint64_t requested{};
    claw::vr::ReceiverTransition<Pin> transition;
};
// As with the pose leases, never release a live graph from DLL teardown.
auto& playerChange = *new PlayerChange();
#endif

void physicsEvent(RE::Actor* actor, std::string_view kind, std::uint32_t sequence = 0) {
#if defined(CLAW_TRACE_VR_POSE_ACK)
    SKSE::log::info("CLAW observation {:08X} {} {}", actor->GetFormID(), kind, sequence);
#endif
    if (auto* source = SKSE::GetModCallbackEventSource()) {
        SKSE::ModCallbackEvent event;
        event.eventName = "CLAWPhysics_Observation"; event.strArg = kind.data();
        event.numArg = static_cast<float>(sequence); event.sender = actor;
        source->SendEvent(&event);
    }
}

claw::PhysicsRejection physicsRejection(std::string_view condition) {
    if (condition == "identity") return claw::PhysicsRejection::identity;
    if (condition == "provider") return claw::PhysicsRejection::provider;
    if (condition == "model") return claw::PhysicsRejection::model;
    if (condition == "weight") return claw::PhysicsRejection::weight;
    if (condition == "domain") return claw::PhysicsRejection::domain;
    if (condition == "token-limit") return claw::PhysicsRejection::tokenLimit;
    return claw::PhysicsRejection::none;
}

void rejectPhysics(RE::Actor* actor, PhysicsBinding& binding, claw::PhysicsRejection reason) {
    auto* state = actors().find(actor->GetFormID());
    if (state && boundTo(*state, binding.pointer) && state->runtimeSerial == binding.runtime) {
        if (reason == claw::PhysicsRejection::model) state->physicsAuthority.requireModel(false);
        else state->physicsAuthority.reject(reason);
        binding.condition = state->physicsAuthority.condition();
    } else binding.condition = "identity";
    binding.ready = false; binding.delivered = false; binding.observation.invalidate();
    physicsPopulationBlocked.insert_or_assign(actor->GetFormID(), binding.runtime);
    physicsEvent(actor, binding.condition);
}

bool isPhysicsAliasPath(std::string_view value) {
    constexpr std::string_view prefix = R"(Actors\WerewolfBeast\CLAW\FirstPerson\)";
    return value.size() > prefix.size() && claw::samePhysicsAssetPath(value.substr(0, prefix.size()), prefix);
}

std::optional<std::pair<std::uint32_t, std::uint32_t>> physicsTriangleExtent(const RE::BSTriShape& shape,
        const RE::NiSkinInstance& skin) {
    const auto& extent = shape.GetTrishapeRuntimeData();
    if (extent.vertexCount && extent.triangleCount)
        return std::pair{extent.vertexCount, extent.triangleCount};
    // Skinned VR shapes may leave inline counts unset. Use the provider's
    // bounded, indexed triangle partition and refuse conflicting inline data.
    const auto partition = skin.skinPartition;
    if (!partition || !partition->vertexCount || !partition->numPartitions || partition->numPartitions > 256 ||
        partition->numPartitions != partition->partitions.size()) return std::nullopt;
    const auto triangles = claw::indexedPhysicsTriangles(partition->partitions);
    if (!triangles || (extent.vertexCount && extent.vertexCount != partition->vertexCount) ||
        (extent.triangleCount && extent.triangleCount != *triangles)) return std::nullopt;
    return std::pair{partition->vertexCount, *triangles};
}

std::optional<claw::PhysicsAliasShapeExtent> physicsAliasShapeExtent(RE::BSGeometry& geometry) {
    const auto* shape = geometry.AsTriShape();
    const auto skin = geometry.GetGeometryRuntimeData().skinInstance;
    const auto data = skin ? skin->skinData : RE::NiPointer<RE::NiSkinData>{};
    if (!shape || !data || !skin->bones || !data->GetBoneCount() || data->GetBoneCount() > 128) return std::nullopt;
    const auto extent = physicsTriangleExtent(*shape, *skin);
    if (!extent) return std::nullopt;
    return claw::PhysicsAliasShapeExtent{extent->first, extent->second, data->GetBoneCount()};
}

std::optional<bool> physicsAliasVisible(const RE::NiAVObject& shape, const RE::NiAVObject& root, bool includeRoot) {
    const auto* object = &shape;
    bool visible = true;
    for (unsigned depth = 0; object && depth < 48; ++depth, object = object->parent) {
        if (object == &root) return visible && (!includeRoot || !object->GetAppCulled());
        visible = visible && !object->GetAppCulled();
    }
    return std::nullopt;
}

std::optional<claw::PhysicsAliasAdmission> observeVRPlayerAlias(RE::Actor& actor, const TargetModelSample& target, bool female) {
    if (!currentWorld().vr || &actor != RE::PlayerCharacter::GetSingleton()) return std::nullopt;
    const auto world = actor.GetBiped(false);
    if (!world) return std::nullopt;
    const auto& active = world->objects[RE::BIPED_OBJECTS::kBody];
    if (!active.item || !active.addon) return std::nullopt;
    const claw::ContactArmorForms forms{active.item->GetFormID(), active.addon->GetFormID()};
    if (forms != claw::stockContactForms) return std::nullopt;
    const auto modelPath = active.part ? boundedPhysicsAliasText(active.part->GetModel()) : std::string_view{};
    if (!isPhysicsAliasPath(modelPath) && std::ranges::none_of(target.roles, [](const auto& geometry) {
        return isPhysicsAliasPath(physicsAliasBodyTri(geometry.get()));
    })) return std::nullopt;

    const auto* base = actor.GetActorBase();
    const auto* race = actor.GetRace();
    const RE::NiPointer<RE::NiAVObject> clone = active.partClone;
    const auto first = actor.GetBiped(true);
    const RE::NiPointer<RE::NiAVObject> firstRoot{actor.Get3D(true)};
    const auto handle = actor.GetHandle();
    const auto slot = RE::BIPED_OBJECTS::kBody;
    std::array<claw::PhysicsAliasShapeObservation, claw::playerAliasContactShapes.size()> shapes{};
    // Journal culls the shared branch. Sample it as a unit so one transition
    // cannot split a single roster into individually hidden and visible parts.
    const auto branchVisible = [&] {
        return clone && target.root ? physicsAliasVisible(*clone, *target.root, true) : std::nullopt;
    };
    const auto before = branchVisible();
    std::size_t used{};
    const auto walk = claw::collectTargetModel<claw::targetModelMaxObjects, shapes.size()>(clone.get(),
        [&](RE::NiAVObject* object) {
            auto* geometry = object->AsGeometry();
            if (!geometry) return claw::TargetModelObject{false};
            if (used < shapes.size()) {
                auto& row = shapes[used++];
                const bool linked = reciprocalPoseRoute(geometry, clone.get());
                row = {boundedPhysicsAliasText(geometry->name.c_str()), physicsAliasBodyTri(geometry),
                    physicsAliasShapeExtent(*geometry).value_or(claw::PhysicsAliasShapeExtent{}),
                    linked && clone ? physicsAliasVisible(*geometry, *clone, false) : std::nullopt};
#if defined(CLAW_TRACE_VR_POSE_ACK)
                static RE::NiAVObject* lastClone{};
                if (clone.get() != lastClone) {
                const auto skin = geometry->GetGeometryRuntimeData().skinInstance;
                const auto* partitions = skin ? skin->skinPartition.get() : nullptr;
                const auto* entry = partitions && !partitions->partitions.empty() ? &partitions->partitions[0] : nullptr;
                SKSE::log::info("CLAW alias shape={} effective={}/{}/{} visible={} raw={} skin={} matrices={} "
                    "partition={}/{} rows={} first={}/{}/{} indexed={} tri={}",
                    row.name, row.extent.vertices, row.extent.triangles, row.extent.bones,
                    row.visible ? static_cast<int>(*row.visible) : -1, !geometry->GetAppCulled(),
                    skin && skin->skinData ? skin->skinData->GetBoneCount() : 0, skin ? skin->numMatrices : 0,
                    partitions ? partitions->vertexCount : 0, partitions ? partitions->numPartitions : 0,
                    partitions ? partitions->partitions.size() : 0, entry ? entry->vertices : 0,
                    entry ? entry->triangles : 0, entry ? entry->strips : 0, entry && entry->triList, row.bodyTri);
                if (used == (female ? 21u : 22u)) lastClone = clone.get();
                }
#endif
            }
            return claw::TargetModelObject{true};
        }, claw::visitModelChildren);
    const auto after = branchVisible();
    if (!before || !after) return claw::PhysicsAliasAdmission::actorOrRouteMismatch;
    if (!*before || !*after)
        for (auto& row : std::span(shapes).first(used))
            if (row.visible.has_value()) row.visible = false;
    const bool attached = handle && base && (base->GetSex() == (female ? RE::SEX::kFemale : RE::SEX::kMale)) &&
        target.root && actor.Is3DLoaded() && actor.Get3D(false) == target.root.get() &&
        actor.loadedData && actor.loadedData->data3D == target.root && actor.GetHandle() == handle &&
        world->actorRef.get().get() == &actor && world->root &&
        // The active Body32 clone and the biped skeleton can be siblings.
        // Require both to belong to this actor's current world tree.
        reciprocalPoseRoute(clone.get(), target.root.get()) && reciprocalPoseRoute(world->root, target.root.get());
    const bool separate = first && firstRoot && first.get() != world.get() && firstRoot.get() != target.root.get();
    const bool alternateEmpty = separate && claw::emptyBodySlot(first->objects[slot]) &&
        claw::emptyBodySlot(first->bufferedObjects[slot]);
    const bool bufferEmpty = claw::emptyBodySlot(world->bufferedObjects[slot]);
    const bool complete = walk.collection == claw::TargetModelCollection::complete && walk.geometries == used;
    claw::PhysicsAliasObservation evidence{actor.GetFormID(), base ? base->GetFormID() : 0U, race ? race->GetFormID() : 0U,
        currentWorld().vr, complete, attached, separate, alternateEmpty, std::span(shapes).first(used), {}};
    if (complete && attached && alternateEmpty && bufferEmpty) {
        const auto& assets = claw::playerBodyAssets(female);
        if (!assets.failure.empty()) SKSE::log::warn("CLAW VR player alias Data pin failed at {}", assets.failure);
        evidence.assets = assets.verified;
    }
    if (actor.Get3D(false) != target.root.get() || actor.GetBiped(false).get() != world.get() ||
        actor.Get3D(true) != firstRoot.get() || actor.GetBiped(true).get() != first.get() ||
        active.partClone != clone || actor.GetActorBase() != base || actor.GetRace() != race || actor.GetHandle() != handle)
        return claw::PhysicsAliasAdmission::actorOrRouteMismatch;
    std::string_view evaluator;
#if defined(CLAW_VR_CONTACTS)
    const auto& plan = claw::physics::ContactPlan(female, true);
    if (plan.layout.identity == compiledPhysicsModel(female).identity && plan.pose.anchors.empty())
        evaluator = claw::playerAliasContactModel;
#endif
    const auto admission = claw::selectContactRoute(forms, std::nullopt, true, bufferEmpty, modelPath, female,
        &evidence, evaluator).aliasAdmission;
#if defined(CLAW_TRACE_VR_POSE_ACK)
    if (admission != claw::PhysicsAliasAdmission::admitted) {
        // The same clone can change between two external geometry samples.
        // Report the actual failed observation, not the last accepted pose.
        if (admission == claw::PhysicsAliasAdmission::shapeMismatch) {
            for (const auto& row : evidence.shapes)
                SKSE::log::info("CLAW Body32 mismatch shape={} extent={}/{}/{} visible={} tri={}",
                    row.name, row.extent.vertices, row.extent.triangles, row.extent.bones,
                    row.visible ? static_cast<int>(*row.visible) : -1, row.bodyTri);
        }
        SKSE::log::info("CLAW Body32 observation admission={} base={:08X} race={:08X} female={} complete={} count={} "
            "attached={} separate={} alternateEmpty={} bufferEmpty={} body={} first={} firstBuffer={} path={}",
            static_cast<int>(admission), evidence.base, evidence.race, female, complete, used,
            attached, separate, alternateEmpty, bufferEmpty, static_cast<bool>(clone),
            first && static_cast<bool>(first->objects[slot].partClone),
            first && static_cast<bool>(first->bufferedObjects[slot].partClone), modelPath);
        SKSE::log::info("CLAW Body32 paths actor={} world={} biped={} bodyTree={} skeletonTree={} nested={}",
            world->actorRef.get().get() == &actor, actor.loadedData && actor.loadedData->data3D == target.root,
            world->root != nullptr, reciprocalPoseRoute(clone.get(), target.root.get()),
            reciprocalPoseRoute(world->root, target.root.get()), reciprocalPoseRoute(clone.get(), world->root));
        spdlog::default_logger()->flush();
    }
#endif
    return admission;
}

std::string_view physicsAliasDiagnostic(claw::PhysicsAliasAdmission admission) {
    switch (admission) {
    case claw::PhysicsAliasAdmission::unobserved: return "no alias evidence";
    case claw::PhysicsAliasAdmission::actorOrRouteMismatch: return "owned active Body32 or view evidence did not match";
    case claw::PhysicsAliasAdmission::assetMismatch: return "effective Data files did not match";
    case claw::PhysicsAliasAdmission::shapeMismatch: return "active shape roster, visibility, extent or BODYTRI did not match";
    case claw::PhysicsAliasAdmission::evaluatorUnavailable: return "exact alias candidate; alias evaluator and host unavailable";
    case claw::PhysicsAliasAdmission::evaluatorMismatch: return "alias evaluator identity did not match";
    case claw::PhysicsAliasAdmission::hidden: return "complete player model hidden";
    case claw::PhysicsAliasAdmission::admitted: return "alias evaluator admitted";
    }
    return "unavailable";
}

#if defined(CLAW_VR_CONTACTS)
// The absence of receivers on the current graphs does not establish a provider
// reset. Keep the complete reservation until a verified full replacement.
bool humanPlayerWithoutReceivers(RE::Actor* actor, bool female) {
    if (!currentWorld().vr || !currentWorld().enabled || !actor || actor != RE::PlayerCharacter::GetSingleton() ||
        !actor->GetRace() || !actors().beastRace() || actor->GetRace() == actors().beastRace() ||
        !actor->Is3DLoaded()) return false;
    const auto& layout = compiledPhysicsModel(female, claw::PhysicsContactRoute::playerAlias);
    return claw::vr::receiversAbsent(layout.slots, actor->Get3D(false), actor->Get3D(true),
        [](auto* root, const auto& node) { return root->GetObjectByName(RE::BSFixedString{node.c_str()}); });
}
#endif

void suspendPhysicsTarget(RE::Actor* actor, PhysicsBinding& binding, std::string_view condition) {
    binding.ready = false;
    binding.observation.deferModel();
    if (binding.delivered && binding.condition == condition) return;
#if defined(CLAW_VR_CONTACTS)
    // A human event on the outgoing wolf graph starts a multi-group detach.
    // The graph can disappear halfway through it, stranding a partial map
    // that is unsafe to load. Stop publishing now, retry on the next actor
    // observation and let the host verify the new graph independently.
    if (condition == "human" && binding.poseRoute == claw::PhysicsContactRoute::playerAlias &&
        actor == RE::PlayerCharacter::GetSingleton() &&
        (binding.transfer || !humanPlayerWithoutReceivers(actor, binding.female))) {
#if defined(CLAW_TRACE_VR_POSE_ACK)
        if (binding.condition != "returning")
            SKSE::log::info("CLAW player returning: waiting for contact transfer and wolf graphs to retire");
#endif
        binding.condition = "returning";
        binding.delivered = false;
        return;
    }
#endif
    binding.delivered = false;
    binding.condition = condition;
    physicsEvent(actor, condition);
}

bool requirePlayerAlias(RE::Actor* actor, PhysicsBinding& binding, claw::PhysicsAliasAdmission alias) {
#if defined(CLAW_VR_CONTACTS)
    auto* ui = alias == claw::PhysicsAliasAdmission::shapeMismatch ? RE::UI::GetSingleton() : nullptr;
    const bool suspend = binding.aliasRecheck.suspend(alias,
        binding.poseRoute == claw::PhysicsContactRoute::playerAlias, ui && ui->IsMenuOpen("Journal Menu"));
#else
    const bool suspend = alias == claw::PhysicsAliasAdmission::hidden;
#endif
    if (alias == claw::PhysicsAliasAdmission::admitted) return true;
    if (suspend) {
#if defined(CLAW_VR_CONTACTS)
        // Settle an in-flight reply against its original claim before cleanup.
        if (binding.transfer && binding.transfer->token && binding.transfer->pending) {
            binding.condition = "hiding";
            return false;
        }
#endif
        if (binding.condition != "unloaded")
            SKSE::log::info("CLAW VR player contact suspended: {}", physicsAliasDiagnostic(alias));
        suspendPhysicsTarget(actor, binding, "unloaded");
        return false;
    }
    SKSE::log::warn("CLAW VR player alias contact {:08X}: {}", actor->GetFormID(), physicsAliasDiagnostic(alias));
    rejectPhysics(actor, binding, claw::PhysicsRejection::model);
    return false;
}

bool requirePhysicsTargetModel(RE::Actor* actor, PhysicsBinding& binding) {
    const auto actual = sampleTargetModel(actor);
    if (const auto alias = observeVRPlayerAlias(*actor, actual, binding.female))
        return requirePlayerAlias(actor, binding, *alias);
    const auto availability = claw::targetModelAvailability(actual.observation);
    if (availability == claw::TargetModelAvailability::ready) return true;
    if (availability == claw::TargetModelAvailability::missing || availability == claw::TargetModelAvailability::ambiguous)
        rejectPhysics(actor, binding, claw::PhysicsRejection::model);
    else deferPhysicsTargetModel(actor->GetFormID());
    return false;
}
} // namespace

void collectPhysicsRoots() {
#if defined(CLAW_VR_CONTACTS)
    playerChange.tick();
#endif
    for (auto it = physicsRoots.begin(); it != physicsRoots.end();) {
        const auto binding = physicsBindings.find(it->first);
        auto* state = actors().find(it->first);
        const bool sameState = state && !state->quarantined &&
            state->runtimeSerial == it->second.owner.runtime && state->runtimePointer == it->second.actor;
        const bool physical = it->second.owner.world == currentWorld().epoch && sameState &&
            ((binding != physicsBindings.end() && binding->second.pointer == it->second.actor) ||
             physicsRegistrationRequests.contains(it->second.actor));
        if (physical) { ++it; continue; }
        if (state && state->physicsAuthority.matches(it->second.owner)) {
            state->physicsAuthority.suspend(); state->physicsAuthority.forgetStamp();
        }
        it = physicsRoots.erase(it); // Main-task-only root/part retirement; cheap rejection history remains in State.
    }
}

void resetPhysics() {
    physicsBindings.clear();
    physicsRegistrationRequests.clear();
    physicsSessionAuthorized = false;
    physicsPopulationEnabled = false;
    physicsPopulationBlocked.clear();
}

void prunePhysicsPopulation() {
    for (auto it = physicsPopulationBlocked.begin(); it != physicsPopulationBlocked.end();) {
        auto* state = actors().find(it->first);
        if (!state || state->runtimeSerial != it->second) it = physicsPopulationBlocked.erase(it);
        else ++it;
    }
}

void deferPhysicsTargetModel(RE::FormID id) {
    if (const auto it = physicsBindings.find(id); it != physicsBindings.end()) {
        auto& binding = it->second;
        binding.observation.deferModel(); binding.ready = false; binding.delivered = false;
        if (binding.condition.empty() || binding.condition == "waiting" || binding.condition == "human" || binding.condition == "unloaded")
            binding.condition = "waiting";
    }
}

// Called only on existing main-task paths, and only for one of the sixteen
// physical registrations/pending requests/cleanup contexts. Virgin State is cheap.
#if defined(CLAW_VR_CONTACTS)
static void followInitialPlayerSex(RE::Actor* actor, State& state, PhysicsBinding& binding) {
    if (!currentWorld().vr || actor != RE::PlayerCharacter::GetSingleton() ||
        !binding.active || binding.pointer != actor || binding.runtime != state.runtimeSerial ||
        binding.world != currentWorld().epoch || !boundTo(state, actor) || state.quarantined ||
        !state.adoptedDefault || state.firstSeenBeast || state.beastWeight >= 0 ||
        binding.snapshot || binding.transfer || binding.fitPending || binding.poseRoute ||
        binding.ready || !binding.capsules.empty() || !actor->GetRace() ||
        !actor->GetRace()->HasKeywordString("ActorTypeNPC") || actor->GetRace() == actors().beastRace()) return;
    const auto sex = npcSex(actor->GetActorBase());
    if (!sex || binding.female == (*sex == claw::Sex::female)) return;
    const bool female = *sex == claw::Sex::female;
    if (!state.physicsAuthority.reselectHumanSex(physicsOwner(state), female ? 1 : 0)) return;
    binding.female = female;
    binding.authorityRevision = state.physicsAuthority.revision();
    SKSE::log::info("CLAW VR initial human contact binding updated before first transformation");
}
#endif

bool observePhysicsContext(RE::Actor* actor, State& state) {
    if (!state.physicsAuthority.engaged()) return true;
    const auto binding = physicsBindings.find(actor->GetFormID());
    if (binding == physicsBindings.end() && !physicsRegistrationRequests.contains(actor)) return true;
    if (!physicsRoots.contains(actor->GetFormID()) && physicsRoots.size() >= 16) return false;
    const auto* base = actor->GetActorBase();
    const auto sex = base ? static_cast<int>(base->GetSex()) : -1;
    const bool loaded = actor->Is3DLoaded();
    RE::NiPointer<RE::NiAVObject> current{loaded ? actor->Get3D(false) : nullptr};
    std::array<RE::NiPointer<RE::NiAVObject>, claw::physicsBipedPartCount> currentParts{};
    claw::PhysicsBodyStamp stamp{reinterpret_cast<std::uintptr_t>(actor->GetRace()),
        reinterpret_cast<std::uintptr_t>(current.get()), sex, actors().beastRace() && actor->GetRace() == actors().beastRace(), loaded};
    static_assert(claw::physicsBipedSlotCount == RE::BIPED_OBJECTS::kTotal);
    if (current) {
        // The current CBPC adapter uses only the third-person graph. Pin newly
        // observed parts before comparing while the lease still holds old ones.
        const auto biped = actor->GetBiped(false);
        if (biped) for (std::size_t slot = 0; slot < claw::physicsBipedSlotCount; ++slot) {
            currentParts[slot].reset(biped->objects[slot].partClone.get());
            currentParts[claw::physicsBipedSlotCount + slot].reset(biped->bufferedObjects[slot].partClone.get());
        }
        for (std::size_t i = 0; i < currentParts.size(); ++i)
            stamp.partClones[i] = reinterpret_cast<std::uintptr_t>(currentParts[i].get());
    }
#if defined(CLAW_VR_CONTACTS)
    // A VR race switch can expose a fully loaded human graph under the new
    // race for one tick. Keep its identities pinned, but do not qualify the
    // graph as a loaded wolf or reject its first actual Body32 as a swap.
    if (currentWorld().vr && stamp.beast && current && actor == RE::PlayerCharacter::GetSingleton()) {
        const auto* prior = state.physicsAuthority.stamp();
        const bool established = prior && prior->beast && prior->loaded;
        if (!established && claw::awaitingFirstWolfBody(sampleTargetModel(actor).observation, established))
            stamp.loaded = false;
    }
#endif
#if defined(CLAW_TRACE_VR_POSE_ACK)
    const auto* priorStamp = state.physicsAuthority.stamp();
    if (!priorStamp || *priorStamp != stamp)
        SKSE::log::info("CLAW physics graph {:08X} raceWolf={} loaded={} changedRoot={} changedParts={}",
            actor->GetFormID(), stamp.beast, stamp.loaded, !priorStamp || stamp.root != priorStamp->root,
            !priorStamp || stamp.partClones != priorStamp->partClones);
#endif
#if defined(CLAW_VR_CONTACTS)
    if (binding != physicsBindings.end()) followInitialPlayerSex(actor, state, binding->second);
#endif
    state.physicsAuthority.observe(stamp); // Old root and every part remain retained through comparison.
    auto& lease = physicsRoots[actor->GetFormID()];
    lease.owner = physicsOwner(state); lease.actor = actor;
    lease.root = std::move(current); lease.parts = std::move(currentParts); // Main-task-only turnover.
    return true;
}

namespace {
void signalPhysicsSnapshot(RE::Actor* actor, const PhysicsBinding& binding) {
    physicsEvent(actor, binding.poseBaseSnapshot ? "pose" : "snapshot", binding.snapshot);
}

void publishPhysics(RE::Actor* actor, PhysicsBinding& binding, std::uint32_t poseBaseSnapshot = 0,
        std::vector<std::int32_t> poseChangedSlots = {}, PhysicsFitWork* job = nullptr) {
    auto* state = actors().find(actor->GetFormID());
    if (!state || !state->physicsAuthority.publishable(physicsOwner(*state), binding.authorityRevision)) return;
    if (!requirePhysicsTargetModel(actor, binding)) return;
    if (nextPhysicsSnapshot >= 0x01000000U) { rejectPhysics(actor, binding, claw::PhysicsRejection::tokenLimit); return; }
    binding.poseBaseSnapshot = poseBaseSnapshot;
    binding.poseChangedSlots = std::move(poseChangedSlots);
    binding.snapshot = nextPhysicsSnapshot++; binding.ready = true; binding.delivered = false;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    const auto published = std::chrono::steady_clock::now();
    binding.poseOffer = {};
    if (job && job->pose) binding.poseOffer.captured = job->pose->captured;
    if (job && job->pose && !poseBaseSnapshot) SKSE::log::info("CLAW posed VR snapshot {} actor {:08X} age {} us",
        binding.snapshot, actor->GetFormID(), std::chrono::duration_cast<std::chrono::microseconds>(
            published - job->pose->captured).count());
#endif
#if defined(CLAW_TRACE_VR_POSE_ACK)
    binding.poseReceipt.reset();
    if (job && job->pose)
        binding.poseReceipt.emplace(PhysicsPoseReceipt{std::move(*job->pose), job->computed, published});
#elif !defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    (void)job;
#endif
    signalPhysicsSnapshot(actor, binding);
}

#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
void discardPhysicsPoseOffer(PhysicsBinding& binding, bool keepPredecessor) {
    // An untouched delta leaves the accepted provider state intact. An attempted
    // write may have changed that ledger and must go through a fresh full fit.
    binding.snapshot = keepPredecessor ? binding.poseBaseSnapshot : 0;
    binding.delivered = binding.snapshot != 0;
    binding.ready = binding.delivered;
    binding.needsFit = !binding.ready;
    binding.poseBaseSnapshot = 0;
    binding.poseChangedSlots.clear();
    binding.offeredCapsules.clear();
    binding.poseOffer = {};
#if defined(CLAW_TRACE_VR_POSE_ACK)
    binding.poseReceipt.reset();
#endif
}
#endif
} // namespace

void invalidatePhysics(RE::FormID id) {
    const auto it = physicsBindings.find(id);
    if (it == physicsBindings.end()) return;
    auto& binding = it->second;
#if defined(CLAW_TRACE_VR_POSE_ACK)
    if (binding.ready) SKSE::log::info("CLAW pose invalidated actor={:08X} snapshot={} claimed={}",
        id, binding.snapshot, binding.poseOffer.claimed);
#endif
    binding.observation.invalidate();
    binding.ready = false;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (binding.poseOffer.captured) discardPhysicsPoseOffer(binding, false);
#endif
}

bool watchesEquipment() {
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
    return true;
#else
    return false;
#endif
}

bool invalidateEquippedPhysics(RE::FormID id, const RE::TESObjectREFR* reference) {
    const auto found = physicsBindings.find(id);
    if (found == physicsBindings.end() || found->second.pointer != reference || !found->second.active) return false;
    invalidatePhysics(id);
    return true;
}

namespace {
RE::NiAVObject* physicsActorRoot(RE::Actor* actor) {
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (currentWorld().vr) return actor->Get3D(false);
#endif
    return actor->Get3D();
}

#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
struct PhysicsPoseGraphRejection {
    std::string_view boundary, subject;
    std::optional<claw::PhysicsAliasAdmission> alias{};
};

constexpr std::string_view splitPoseChest = "body_CLAWChest";

RE::NiPointer<RE::BSGeometry> sampleSplitPoseChest(RE::NiAVObject& clone) {
    const RE::BSFixedString name{splitPoseChest.data()};
    RE::NiPointer<RE::BSGeometry> chest;
    std::size_t matches{};
    const auto walk = claw::collectTargetModel(&clone, [&](RE::NiAVObject* object) {
        auto* geometry = object->AsGeometry();
        if (object->name == name) {
            ++matches;
            if (geometry && !chest) chest.reset(geometry);
        }
        return claw::TargetModelObject{geometry != nullptr};
    }, claw::visitModelChildren);
    if (walk.collection != claw::TargetModelCollection::complete || matches != 1) return {};
    return chest;
}

constexpr std::array<std::pair<std::string_view, std::size_t>, 4> stockHeadEarSlots{{
    {"NPC EarL [EarL]Bone01", 8}, {"NPC EarL [EarL]Bone02", 10},
    {"NPC EarR [EarR]Bone01", 15}, {"NPC EarR [EarR]Bone02", 16},
}};

std::string_view stockHeadEarMatrixRefusal(const RE::NiSkinInstance& head, const RE::NiAVObject& ear, std::size_t slot) {
    const auto count = head.skinData ? head.skinData->GetBoneCount() : 0U;
    if (count > 128 || slot >= count || head.numMatrices != count || !head.bones || !head.boneWorldTransforms)
        return "stock head palette or matrix table unavailable";
    // The authored stock endpoints name this exact palette slot. A missing NiAVObject
    // entry can be backed by the renderer's actual pointer to the actor bone's transform.
    if (head.bones[slot] && head.bones[slot] != &ear) return "stock head palette slot points to a different bone";
    if (head.boneWorldTransforms[slot] != &ear.world) return "stock head matrix slot does not point to the owned ear";
    for (std::size_t index = 0; index < count; ++index)
        if (index != slot && head.boneWorldTransforms[index] == &ear.world) return "stock head has duplicate ear matrix entries";
    return {};
}

std::optional<PhysicsPoseGraph> samplePhysicsPoseGraph(RE::Actor* actor, bool female, PhysicsPoseGraphRejection* reason = nullptr) {
    const auto reject = [&](std::string_view boundary, std::string_view subject = {}) {
        if (reason) *reason = {boundary, subject};
        return std::nullopt;
    };
    const auto target = sampleTargetModel(actor);
    if (claw::targetModelAvailability(target.observation) != claw::TargetModelAvailability::ready ||
        !actor->loadedData || actor->loadedData->data3D != target.root) return reject("target roster or loaded root");
    const auto biped = actor->GetBiped(false);
    if (!biped || biped->actorRef.get().get() != actor) return reject("biped ownership");
    const auto& part = biped->objects[RE::BIPED_OBJECTS::kBody];
    if (!part.item || !part.addon || !reciprocalPoseRoute(part.partClone.get(), target.root.get())) return reject("attached Body32");
    const claw::ContactArmorForms active{part.item->GetFormID(), part.addon->GetFormID()};
    PhysicsPoseGraph result;
    result.clone = part.partClone;
    RE::NiPointer<RE::BSGeometry> ear;
    if (active != claw::stockContactForms) {
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
        if (!claw::isEquippedPlayerWolfBody(actor, *biped, female)) return reject("equipped armor identity");
        const auto geometry = claw::observeEquippedWolfGeometry(*result.clone, female);
        if (!geometry) return reject("equipped geometry marker");
        ear.reset(geometry->ear);
        result.marker.reset(geometry->marker);
        result.route = claw::PhysicsContactRoute::equipped;
#else
        return reject("unsupported armor forms");
#endif
    }
#if defined(CLAW_VR_CONTACTS)
    if (const auto alias = observeVRPlayerAlias(*actor, target, female)) {
        if (*alias != claw::PhysicsAliasAdmission::admitted) {
            if (reason) reason->alias = *alias;
            return std::nullopt;
        }
        result.route = claw::PhysicsContactRoute::playerAlias;
    }
#endif
    const auto& support = compiledPhysicsPose(female, result.route);
    result.bones.resize(support.bones.size());
    RE::NiPointer<RE::NiSkinInstance> stockHead;
    const auto readShape = [&](const claw::physics::PoseShapeRoute& route, bool pose) {
        const auto rejectShape = [&](std::string_view boundary, std::string_view subject) {
            reject(boundary, subject);
            return false;
        };
        RE::NiPointer<RE::BSGeometry> geometry;
        if (route.name == claw::equippedEarShape) geometry = ear;
        else if (route.name == splitPoseChest) geometry = sampleSplitPoseChest(*result.clone);
        else if (const auto role = std::ranges::find(claw::targetModelRoles, route.name); role != claw::targetModelRoles.end())
            geometry = target.roles[role - claw::targetModelRoles.begin()];
        if (!geometry || !reciprocalPoseRoute(geometry.get(), result.clone.get())) return rejectShape("shape attachment", route.name);
        const auto* shape = geometry->AsTriShape();
        const auto* tri = netimmerse_cast<RE::NiStringExtraData*>(geometry->GetExtraData("BODYTRI"));
        if (!shape || !tri || !tri->value || !claw::samePhysicsAssetPath(tri->value, route.bodyTri))
            return rejectShape("shape type or BODYTRI", route.name);
        const auto skin = geometry->GetGeometryRuntimeData().skinInstance;
        const auto data = skin ? skin->skinData : RE::NiPointer<RE::NiSkinData>{};
        if (!data || !skin->bones || route.bones > 128 || data->GetBoneCount() != route.bones)
            return rejectShape("skin bone count or palette missing", route.name);

        const auto extent = physicsTriangleExtent(*shape, *skin);
        if (!extent) return rejectShape("triangle partition unavailable or inconsistent with inline counts", route.name);
        if (extent->first != route.vertices || extent->second != route.triangles)
            return rejectShape("effective vertex or triangle count differs from the compiled route", route.name);
        result.shapes.push_back(geometry);
        result.skins.push_back(skin);
        result.binds.push_back(data);
        const auto& inlineExtent = shape->GetTrishapeRuntimeData();
        if (result.route == claw::PhysicsContactRoute::equipped || !inlineExtent.vertexCount || !inlineExtent.triangleCount)
            result.partitions.push_back(skin->skinPartition);
        if (result.route == claw::PhysicsContactRoute::stock && actor != RE::PlayerCharacter::GetSingleton() && route.name == "head")
            stockHead = skin;
#if !defined(CLAW_VR_CONTACTS)
        if (!pose) return true;
        for (std::size_t index = 0; index < route.bones; ++index) {
            auto* bone = skin->bones[index];
            if (!bone || !bone->name.c_str()) continue;
            const auto field = std::ranges::find(support.bones, std::string_view{bone->name.c_str()});
            if (field == support.bones.end()) continue;
            auto& current = result.bones[field - support.bones.begin()];
            if ((current && current.get() != bone) || !reciprocalPoseRoute(bone, target.root.get()))
                return rejectShape("conflicting or unattached skin palette node", *field);
            current.reset(bone);
        }
#endif
        return true;
    };
    for (const auto& route : support.shapes)
        if (!readShape(route, true)) return std::nullopt;
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
    if (result.route == claw::PhysicsContactRoute::equipped)
        for (const auto& route : claw::physics::CompiledEquippedVRContactShapes(female))
            if (!readShape(route, false)) return std::nullopt;
#endif
#if defined(CLAW_VR_CONTACTS)
    std::string_view subject;
    if (!claw::vr::resolveFrames(result, support, target.root.get(), reciprocalPoseRoute, subject))
        return reject("indexed skin or receiver frame unavailable", subject);
#else
    for (std::size_t field = 0; field < result.bones.size(); ++field) {
        if (result.bones[field]) continue;
        const auto name = support.bones[field];
        const auto slot = std::ranges::find_if(stockHeadEarSlots, [name](const auto& entry) { return entry.first == name; });
        if (!stockHead || slot == stockHeadEarSlots.end()) return reject("missing skin palette node", name);
        auto* earBone = target.root->GetObjectByName(RE::BSFixedString{name.data()});
        if (!earBone || !reciprocalPoseRoute(earBone, target.root.get())) return reject("owned ear node unavailable", name);
        if (!reciprocalPoseRoute(stockHead->rootParent, target.root.get())) return reject("stock head skin root is outside the actor", name);
        const auto refusal = stockHeadEarMatrixRefusal(*stockHead, *earBone, slot->second);
        if (!refusal.empty()) return reject(refusal, name);
        result.bones[field].reset(earBone);
    }
    std::vector<bool> ownerChecked(result.bones.size());
    for (const auto& region : support.model.regions) {
        if (region.owner >= result.bones.size()) return reject("compiled provider owner index");
        if (ownerChecked[region.owner]) continue;
        // The provider resolves attachment names from loadedData->data3D.
        const RE::BSFixedString name{support.bones[region.owner].data()};
        if (target.root->GetObjectByName(name) != result.bones[region.owner].get())
            return reject("provider name resolves to a different node", support.bones[region.owner]);
        ownerChecked[region.owner] = true;
    }
#endif
    return result;
}

PhysicsPoseSample samplePhysicsPose(const PhysicsPoseGraph& graph, const RE::NiPoint3& origin) {
    PhysicsPoseSample result;
    result.captured = std::chrono::steady_clock::now();
#if defined(CLAW_TRACE_VR_POSE_ACK)
    result.origin = {origin.x, origin.y, origin.z};
#endif
    result.world.reserve(graph.bones.size());
    result.worldToBone.reserve(graph.bones.size());
#if defined(CLAW_VR_CONTACTS)
    result.scales.reserve(graph.frames.size());
    for (const auto* source : graph.frames) {
        const auto world = *source;
        result.scales.push_back(world.scale);
#else
    for (const auto& bone : graph.bones) {
        const auto world = bone->world;
#endif
        if (!std::isfinite(world.scale) || world.scale <= 0)
            throw std::invalid_argument("Invalid pose scale at frame " + std::to_string(result.world.size()));
        claw::physics::PoseAffine transform{};
        for (unsigned row = 0; row < 3; ++row) for (unsigned column = 0; column < 3; ++column)
            transform[row * 4 + column] = static_cast<double>(world.rotate.entry[row][column]) * world.scale;
        transform[3] = static_cast<double>(world.translate.x) - origin.x;
        transform[7] = static_cast<double>(world.translate.y) - origin.y;
        transform[11] = static_cast<double>(world.translate.z) - origin.z;
        result.worldToBone.push_back(claw::physics::InvertPoseAffine(transform));
        result.world.push_back(transform);
    }
    return result;
}

#if !defined(CLAW_VR_CONTACTS)
const claw::physics::PosedContactSupport& physicsPoseFitter(bool female, claw::PhysicsContactRoute route) {
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
    if (route == claw::PhysicsContactRoute::equipped) {
        static const claw::physics::PosedContactSupport maleModel{compiledPhysicsPose(false, claw::PhysicsContactRoute::equipped).model},
            femaleModel{compiledPhysicsPose(true, claw::PhysicsContactRoute::equipped).model};
        return female ? femaleModel : maleModel;
    }
#else
    (void)route;
#endif
    static const claw::physics::PosedContactSupport maleModel{compiledPhysicsPose(false, claw::PhysicsContactRoute::stock).model},
        femaleModel{compiledPhysicsPose(true, claw::PhysicsContactRoute::stock).model};
    return female ? femaleModel : maleModel;
}

#endif
std::vector<claw::physics::Capsule> fitPhysicsPose(const PhysicsFitWork& job, const claw::physics::Model& compiled,
        std::span<const double> values) {
#if defined(CLAW_VR_CONTACTS)
    const auto& plan = claw::physics::ContactPlan(job.female, job.route == claw::PhysicsContactRoute::playerAlias);
    if (&plan.layout != &compiled) throw std::invalid_argument("VR layout changed");
    return plan.evaluate(job.pose->world, job.pose->worldToBone, job.pose->scales,
        job.weight, values, job.acceptedPoseCapsules);
#else
    const auto& support = compiledPhysicsPose(job.female, job.route);
    const auto& model = physicsPoseFitter(job.female, job.route);
    if (support.modelIdentity != compiled.identity || !std::ranges::equal(support.morphs, compiled.morphs) ||
        !claw::physics::VRPoseSlotsMatch(support.slotIndexes) || support.slotIndexes.size() != support.model.regions.size())
        throw std::invalid_argument("VR pose table does not match the selected collider model");
    std::vector<claw::physics::Vec3> points(support.model.vertices.size()), scratch;
    std::vector<claw::physics::Capsule> posed(support.slotIndexes.size());
    model.skin(job.pose->world, job.weight, values, points);
    model.fit(job.pose->worldToBone, points, scratch, posed, job.acceptedPoseCapsules,
              claw::physics::PoseCapsulePrecision::provider);
    for (std::size_t i = 0; i < posed.size(); ++i) {
        const auto slot = support.slotIndexes[i];
        if (slot >= compiled.slots.size() || !compiled.slots[slot].active ||
            compiled.slots[slot].node != support.bones[support.model.regions[i].owner])
            throw std::invalid_argument("VR pose table does not own the requested collider index");
    }
    return posed;
#endif
}
#endif
} // namespace

void offerPhysicsPopulation() {
    if (physicsPopulationEnabled) {
        unsigned emitted{};
        for (const auto& [id, state] : actors().all()) {
            if (emitted >= 16) break;
            if (!state.runtimeSerial || state.quarantined || physicsBindings.contains(id)) continue;
            if (state.physicsAuthority.engaged()) continue; // Released/rejected history needs explicit fresh qualification.
            const auto blocked = physicsPopulationBlocked.find(id);
            if (blocked != physicsPopulationBlocked.end() && blocked->second == state.runtimeSerial) continue;
            const auto witness = std::as_const(state.runtimeHandle).get();
            auto* actor = witness.get();
            if (!actor || actor != state.runtimePointer || !currentOwner(actor) || actor->GetRace() != actors().beastRace() ||
                !actor->Is3DLoaded() || !physicsActorRoot(actor)) continue;
            if (auto* source = SKSE::GetModCallbackEventSource()) {
                SKSE::ModCallbackEvent event;
                event.eventName = "CLAWPhysics_Candidate"; event.strArg = "known-loaded-beast";
                event.numArg = 0; event.sender = actor; source->SendEvent(&event); ++emitted;
            }
        }
    }
}

std::jthread startPhysicsWorker() {
#if defined(CLAW_PHYSICS_MODEL_HEADER)
    return std::jthread([](std::stop_token stop) {
        while (!stop.stop_requested()) {
            PhysicsFitWork job;
            {
                std::unique_lock lock(physicsWorkMutex);
                if (!physicsWorkReady.wait(lock, stop, [] { return !physicsWork.empty(); })) return;
                job = std::move(physicsWork.front()); physicsWork.pop_front();
            }
            std::vector<claw::physics::Capsule> capsules;
            std::string error;
            try {
                const auto& compiled = compiledPhysicsModel(job.female, job.route);
                const std::vector<double> values(job.values.begin(), job.values.end());
#if defined(CLAW_VR_CONTACTS)
                if (!job.pose) throw std::invalid_argument("VR contacts require a live pose");
                if (!job.poseBaseSnapshot) capsules.resize(compiled.slots.size());
#else
                if (!job.poseBaseSnapshot) capsules = claw::physics::Evaluate(compiled, values, job.weight);
#endif
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
                if (job.pose) {
                    auto posed = fitPhysicsPose(job, compiled, values);
                    const auto slots = compiledPhysicsPose(job.female, job.route).slotIndexes;
                    if (job.poseBaseSnapshot) capsules = std::move(posed);
                    else for (std::size_t i = 0; i < slots.size(); ++i) capsules[slots[i]] = posed[i];
                }
#endif
            } catch (const std::exception& failure) { error = failure.what(); }
#if defined(CLAW_TRACE_VR_POSE_ACK)
            job.computed = std::chrono::steady_clock::now();
#endif
            if (stop.stop_requested()) return;
            currentWorld().tasks->AddTask([job = std::move(job), capsules = std::move(capsules), error = std::move(error)]() mutable {
                std::lock_guard lock(actors().mutex);
                const auto found = physicsBindings.find(job.id);
                if (found == physicsBindings.end() || found->second.registration != job.registration) return;
                auto& binding = found->second; binding.fitPending = false;
                if (!currentWorld().enabled || job.world != currentWorld().epoch || binding.world != job.world || !binding.active ||
                    binding.generation != job.generation || !binding.condition.empty() ||
                    binding.observation.root != job.root || binding.observation.sequence != job.observationSequence ||
                    binding.observation.dirty || binding.observation.stablePasses < 2 || binding.observation.published != job.values ||
                    binding.observation.publishedWeight != job.weight) return;
                if (job.poseBaseSnapshot && (!binding.ready || !binding.delivered || binding.needsFit ||
                    binding.snapshot != job.poseBaseSnapshot)) return;
                const auto witness = std::as_const(binding.actor).get();
                auto* actor = witness.get();
                auto* state = actors().find(job.id);
                if (!actor || actor != binding.pointer || !currentOwner(actor) || !state ||
                    state->quarantined || !boundTo(*state, actor) || state->runtimeSerial != binding.runtime ||
                    !state->physicsAuthority.publishable(physicsOwner(*state), binding.authorityRevision)) return;
                if (!observePhysicsContext(actor, *state)) { rejectPhysics(actor, binding, claw::PhysicsRejection::identity); return; }
                if (!state->physicsAuthority.publishable(physicsOwner(*state), binding.authorityRevision) ||
                    !actor->Is3DLoaded() || reinterpret_cast<std::uintptr_t>(physicsActorRoot(actor)) != job.root || actor->GetRace() != actors().beastRace()) return;
                if (!requirePhysicsTargetModel(actor, binding)) return;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
                if (job.pose) {
                    PhysicsPoseGraphRejection refusal;
                    const auto geometry = samplePhysicsPoseGraph(actor, job.female, &refusal);
                    if (refusal.alias) {
                        requirePlayerAlias(actor, binding, *refusal.alias);
                        return;
                    }
                    if (binding.poseRoute != job.route || !geometry || geometry->route != job.route ||
                        *geometry != physicsRoots.at(job.id).poseGraph) {
                        rejectPhysics(actor, binding, claw::PhysicsRejection::model); return;
                    }
                }
#endif
                if (!morphProviderAvailable()) { rejectPhysics(actor, binding, claw::PhysicsRejection::provider); return; }
                const auto* base = actor->GetActorBase();
                const float rawWeight = base ? base->weight : std::numeric_limits<float>::quiet_NaN();
                if (!base) { rejectPhysics(actor, binding, claw::PhysicsRejection::identity); return; }
                if (!std::isfinite(rawWeight) || rawWeight < 0 || rawWeight > 100) {
                    rejectPhysics(actor, binding, claw::PhysicsRejection::weight); return;
                }
                if (rawWeight / 100.0F != job.weight) return;
                if (base->GetSex() != (binding.female ? RE::SEX::kFemale : RE::SEX::kMale)) {
                    rejectPhysics(actor, binding, claw::PhysicsRejection::identity); return;
                }
                // A writer can change a foreign key while the pure fit runs.
                // Re-read the exact provider aggregate before publishing it.
                for (std::size_t index = 0; index < binding.names.size(); ++index)
                    if (effectiveMorph(actor, binding.names[index].c_str()) != job.values[index]) {
                        binding.observation.invalidate(); binding.ready = false; return;
                    }
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
                // Full TRI/weight refits use pose data too. Keep the requested
                // refit pending until a fresh result is ready on this task.
                if (currentWorld().vr && (!job.pose ||
                    !claw::physics::VRPoseCaptureCurrent(job.pose->captured, std::chrono::steady_clock::now()))) return;
#endif
                if (!error.empty()) {
                    SKSE::log::warn("CLAW physics fit: {}", error);
                    rejectPhysics(actor, binding, claw::PhysicsRejection::domain); return;
                }
                binding.needsFit = false;
                std::vector<std::int32_t> changed;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
                if (job.poseBaseSnapshot) {
                    // The worker kept unchanged capsules only when they still
                    // enclosed the new support. The accepted token is pinned above.
                    const auto slots = compiledPhysicsPose(job.female, job.route).slotIndexes;
                    if (capsules.size() != slots.size() || binding.capsules.size() != compiledPhysicsModel(job.female, job.route).slots.size()) {
                        rejectPhysics(actor, binding, claw::PhysicsRejection::model); return;
                    }
                    std::vector<claw::physics::Capsule> offered;
                    for (std::size_t i = 0; i < slots.size(); ++i) {
                        const auto slot = slots[i];
                        if (binding.capsules[slot] != capsules[i]) {
                            if (changed.empty()) offered = binding.capsules;
                            changed.push_back(static_cast<std::int32_t>(slot));
                            offered[slot] = capsules[i];
                        }
                    }
                    if (changed.empty()) return;
                    binding.offeredCapsules = std::move(offered);
                } else if (job.pose) binding.offeredCapsules = std::move(capsules);
                else
#endif
                { binding.capsules = std::move(capsules); }
                publishPhysics(actor, binding, job.poseBaseSnapshot, std::move(changed), &job);
            });
        }
    });
#else
    return {};
#endif
}

namespace {
#if defined(CLAW_PHYSICS_MODEL_HEADER)
void queuePhysicsFit(RE::Actor* actor, PhysicsBinding& binding, std::uint32_t poseBaseSnapshot = 0) {
    if (binding.fitPending || (!poseBaseSnapshot && !binding.needsFit) || binding.observation.stablePasses < 2 ||
        binding.observation.candidate != binding.observation.published ||
        binding.observation.weight != binding.observation.publishedWeight) return;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (binding.poseOffer.claimed) return;
#endif
    const auto id = actor->GetFormID();
    PhysicsFitWork job{id, binding.world, binding.registration, binding.observation.root,
        binding.generation, binding.female, binding.observation.published, binding.observation.publishedWeight,
        binding.observation.sequence, poseBaseSnapshot};
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    std::optional<PhysicsPoseGraph> graph;
    if (currentWorld().vr) {
        const auto lease = physicsRoots.find(id);
        if (lease == physicsRoots.end() || !lease->second.root || lease->second.root.get() != physicsActorRoot(actor)) return;
        PhysicsPoseGraphRejection refusal;
        graph = samplePhysicsPoseGraph(actor, binding.female, &refusal);
        if (!graph || (binding.poseRoute && *binding.poseRoute != graph->route)) {
            // Preserve the actual failed scan. Reading again can cross a menu
            // transition and turn a recoverable suspension into a rejection.
            if (refusal.alias) {
                requirePlayerAlias(actor, binding, *refusal.alias);
                return;
            }
            if (!graph && actor == RE::PlayerCharacter::GetSingleton() && !requirePhysicsTargetModel(actor, binding)) return;
            if (graph) refusal = {"active pose route changed", {}};
            SKSE::log::warn("CLAW posed VR model does not match the admitted skin and provider attachment route for {:08X}: {} {}",
                id, refusal.boundary, refusal.subject);
            rejectPhysics(actor, binding, claw::PhysicsRejection::model);
            return;
        }
        binding.poseRoute = job.route = graph->route;
        try { job.pose = samplePhysicsPose(*graph, lease->second.root->world.translate); }
        catch (const std::invalid_argument& e) {
#if defined(CLAW_TRACE_VR_POSE_ACK)
            SKSE::log::warn("CLAW incomplete pose {:08X} {}", id, e.what());
#endif
            return; // A later observation may have a complete pose.
        }
        if (poseBaseSnapshot) {
            const auto slots = compiledPhysicsPose(job.female, job.route).slotIndexes;
            if (std::ranges::any_of(slots, [&](std::size_t slot) { return slot >= binding.capsules.size(); })) {
                rejectPhysics(actor, binding, claw::PhysicsRejection::model); return;
            }
            job.acceptedPoseCapsules.reserve(slots.size());
            for (const auto slot : slots) job.acceptedPoseCapsules.push_back(binding.capsules[slot]);
        }
    }
#endif
    std::lock_guard lock(physicsWorkMutex);
    if (physicsWork.size() >= 16) return; // Bounded; the next main scan retries.
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (graph) physicsRoots.at(id).poseGraph = std::move(*graph);
#endif
    physicsWork.push_back(std::move(job));
    binding.fitPending = true;
    physicsWorkReady.notify_one();
}
#endif
} // namespace

void observePhysics(RE::Actor* actor, bool retryPose) {
    if (!actor) return;
    const auto found = physicsBindings.find(actor->GetFormID());
    if (found == physicsBindings.end()) return;
    auto& binding = found->second;
    if (!binding.active) return;
    auto* state = actors().find(actor->GetFormID());
    const auto witness = std::as_const(binding.actor).get();
    const auto* observedBase = actor->GetActorBase();
    const float rawWeight = observedBase ? observedBase->weight : std::numeric_limits<float>::quiet_NaN();
    if (binding.pointer != actor) {
        if (state && state->runtimeSerial == binding.runtime &&
            state->physicsAuthority.matches({binding.world, binding.runtime}))
            state->physicsAuthority.reject(claw::PhysicsRejection::identity);
        binding.ready = false; binding.observation.invalidate(); binding.condition = "identity";
        if (witness && witness.get() == binding.pointer) physicsEvent(witness.get(), "identity");
        return;
    }
    auto condition = [&]() -> std::string {
        if (!currentWorld().enabled || binding.world != currentWorld().epoch || !currentOwner(actor) || !witness || witness.get() != actor ||
            binding.pointer != actor || !state || state->quarantined ||
            !boundTo(*state, actor) || state->runtimeSerial != binding.runtime) return "identity";
        if (!morphProviderAvailable()) return "provider";
        const auto* base = observedBase;
        if (!base) return "identity";
        if (!std::isfinite(rawWeight) || rawWeight < 0 || rawWeight > 100) return "weight";
#if defined(CLAW_VR_CONTACTS)
        followInitialPlayerSex(actor, *state, binding);
#endif
        if (base->GetSex() != (binding.female ? RE::SEX::kFemale : RE::SEX::kMale)) return "identity";
        return {};
    }();
    if (!condition.empty()) { rejectPhysics(actor, binding, physicsRejection(condition)); return; }
    if (!observePhysicsContext(actor, *state)) {
        rejectPhysics(actor, binding, claw::PhysicsRejection::identity); return;
    }
    auto& authority = state->physicsAuthority;
    if (authority.rejected()) {
        binding.ready = false; binding.observation.invalidate(); binding.observation.root = 0;
        const std::string terminal{authority.condition()};
        if (binding.condition != terminal) binding.delivered = false;
        binding.condition = terminal;
        physicsPopulationBlocked.insert_or_assign(actor->GetFormID(), binding.runtime);
        if (!binding.delivered) physicsEvent(actor, binding.condition);
        return;
    }
    if (!authority.renewable(physicsOwner(*state))) { binding.ready = false; return; }
    if (!actors().beastRace() || actor->GetRace() != actors().beastRace()) condition = "human";
    else if (!actor->Is3DLoaded() || !physicsActorRoot(actor) ||
             (authority.stamp() && !authority.stamp()->loaded)) condition = "unloaded";
    const auto root = reinterpret_cast<std::uintptr_t>(physicsActorRoot(actor));
    if (!condition.empty()) {
        suspendPhysicsTarget(actor, binding, condition);
        return;
    }
#if defined(CLAW_VR_CONTACTS)
    if (binding.condition == "hiding") {
        if (!binding.transfer) suspendPhysicsTarget(actor, binding, "unloaded");
        return;
    }
#endif
    // Missing roles can be an in-place graph edit with identical skeleton and
    // biped pointers. Never reapply or refit merely because invalidation cleared
    // the old candidate while a required model is unavailable.
    if (!requirePhysicsTargetModel(actor, binding)) return;
    if (!binding.condition.empty() || binding.authorityRevision != authority.revision()) {
        if (binding.condition != "waiting") binding.delivered = false;
        binding.condition = "waiting";
        if (!binding.delivered) physicsEvent(actor, "ready");
        return; // Host must renew the exact generation after a lifecycle change.
    }
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (binding.ready && binding.poseOffer.expired(std::chrono::steady_clock::now()))
        discardPhysicsPoseOffer(binding, true);
#endif
    std::vector<float> values;
    const float normalizedWeight = rawWeight / 100.0F;
    for (const auto& name : binding.names) values.push_back(effectiveMorph(actor, name.c_str()));
    if (!claw::validPhysicsValues(values)) {
        // Reject before triggering an engine update on known-invalid provider
        // data. Expire the old snapshot and reuse fitted-domain cleanup.
        rejectPhysics(actor, binding, claw::PhysicsRejection::domain);
        return;
    }
    // Apply the provider's current effective coefficients on this main task.
    // The pinned SKEE implementation joins morph workers and executes partition
    // updates before returning on its main thread. Sample again on a later pass.
    if (binding.observation.candidate != values || binding.observation.weight != normalizedWeight) {
        binding.ready = false;
        physicsEvent(actor, "refit", binding.snapshot); // Old capsules are no longer current geometry.
        applyObservedMorphs(actor);
        if (!currentOwner(actor) || actor->GetRace() != actors().beastRace() || reinterpret_cast<std::uintptr_t>(physicsActorRoot(actor)) != root) {
            if (currentOwner(actor)) observePhysicsContext(actor, *state);
            invalidatePhysics(actor->GetFormID()); return;
        }
        if (!requirePhysicsTargetModel(actor, binding)) return;
    }
    if (!binding.observation.observe(root, std::move(values), normalizedWeight)) {
        if (!binding.ready) physicsEvent(actor, "refit", binding.snapshot);
#if defined(CLAW_PHYSICS_MODEL_HEADER)
        queuePhysicsFit(actor, binding);
#endif
        if (binding.ready && !binding.delivered && (retryPose || !binding.poseBaseSnapshot))
            signalPhysicsSnapshot(actor, binding);
        return;
    }
#if defined(CLAW_PHYSICS_MODEL_HEADER)
    binding.ready = false; binding.needsFit = true;
    queuePhysicsFit(actor, binding);
#else
    publishPhysics(actor, binding);
#endif
}

void watchPlayerTransformation(RE::ScriptEventSourceHolder& source) {
#if defined(CLAW_VR_CONTACTS)
    source.AddEventSink<RE::TESMagicEffectApplyEvent>(&playerChange);
#else
    (void)source;
#endif
}

std::chrono::milliseconds physicsPosePeriod() {
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    return claw::physics::vrPosePeriod;
#else
    return {};
#endif
}

void queuePhysicsPoseScan() {
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    static std::atomic<bool> pending{};
    if (!currentWorld().enabled || !currentWorld().tasks || pending.exchange(true)) return;
    const auto token = currentWorld().epoch.load();
    currentWorld().tasks->AddTask([token] {
        pending = false;
        std::lock_guard lock(actors().mutex);
        if (!currentWorld().enabled || token != currentWorld().epoch) return;
#if defined(CLAW_VR_CONTACTS)
        playerChange.tick();
#endif
#if defined(CLAW_VR_CONTACTS) && defined(CLAW_TRACE_VR_POSE_ACK)
        if (currentWorld().vr && !physicsBindings.empty()) {
            claw::vr::testing::observe();
            for (const auto& [id, binding] : physicsBindings) {
                const auto lease = physicsRoots.find(id);
                if (!binding.active || !binding.ready || binding.world != token ||
                    !binding.poseRoute || lease == physicsRoots.end()) continue;
                const auto actor = binding.actor.get();
                if (!actor || actor.get() != binding.pointer || actor->Get3D(false) != lease->second.root.get()) continue;
                claw::vr::testing::receiverFrames(id, binding.delivered ? binding.snapshot : binding.poseBaseSnapshot,
                    lease->second.root.get(), lease->second.poseGraph, compiledPhysicsPose(binding.female, *binding.poseRoute));
            }
            // Publish the complete wand/receiver sample before the harness can stop.
            spdlog::default_logger()->flush();
        }
#endif
        static RE::FormID captureCursor{}, deliveryCursor{};
        const auto visitOne = [token](RE::FormID& cursor, bool retry) {
            auto next = physicsBindings.upper_bound(cursor);
            for (std::size_t left = physicsBindings.size(); left; --left) {
                if (next == physicsBindings.end()) next = physicsBindings.begin();
                auto& [id, binding] = *next++;
                if (!binding.active || binding.fitPending || binding.world != token) continue;
                if (binding.ready) {
                    if (binding.needsFit || binding.observation.dirty || !binding.condition.empty()) continue;
                    if (retry ? binding.delivered || binding.poseOffer.claimed : !binding.delivered) continue;
                } else {
                    // The player can reveal the same model between actor scans.
                    // Recheck only after cleanup or for the second stable sample.
                    // Never offer a pose directly from a suspended binding.
                    if (!retry || binding.poseRoute != claw::PhysicsContactRoute::playerAlias) continue;
                    const bool suspended = binding.condition == "hiding" || binding.condition == "unloaded";
                    const bool settling = binding.condition.empty() && binding.observation.stablePasses == 1;
                    if (!suspended && !settling) continue;
                }
                auto* state = actors().find(id);
                const auto actor = std::as_const(binding.actor).get();
                if (!state || !actor || actor.get() != binding.pointer || !currentOwner(actor.get()) ||
                    !boundTo(*state, actor.get()) || state->quarantined ||
                    state->runtimeSerial != binding.runtime ||
                    !state->physicsAuthority.publishable(physicsOwner(*state), binding.authorityRevision) ||
                    actor->GetRace() != actors().beastRace() || !actor->Is3DLoaded()) continue;
                cursor = id;
                if (retry) observePhysics(actor.get(), true);
                else queuePhysicsFit(actor.get(), binding, binding.snapshot);
                return;
            }
        };
        // Keep retrying one actor independently of queueing the next capture.
        // A busy host must not wait for the ordinary actor scan to try again.
        visitOne(deliveryCursor, true);
        visitOne(captureCursor, false);
    });
#endif
}

namespace {
// Admission is a cached VM boundary; all actor/graph/provider reads stay on the
// existing main task. The fixed caller token is never adopted from current state.
bool registerPhysics(RE::Actor* actor, std::int32_t generation,
    std::vector<RE::BSFixedString> names, RE::BSFixedString model, RE::BSFixedString evidence,
    RE::BSFixedString expectedSession, claw::PhysicsAdmission admission) {
    if (!actor || generation < 0 || !currentWorld().tasks || !model.c_str()[0] || !evidence.c_str()[0] ||
        std::strlen(model.c_str()) > 160 || std::strlen(evidence.c_str()) > 1024) return false;
    std::vector<std::string> ordered;
    for (const auto& name : names) ordered.emplace_back(name.c_str());
    if (!claw::validPhysicsNames(ordered)) return false;
    std::string modelName(model.c_str()), evidenceName(evidence.c_str()), session(expectedSession.c_str());
    std::unique_lock lock(actors().mutex);
    if (!physicsSessionAuthorized || !physicsSessionMatches(expectedSession.c_str()) ||
        (admission == claw::PhysicsAdmission::initialPopulation && !physicsPopulationEnabled)) return false;
    auto* cached = actors().find(actor->formID);
    if (!cached || cached->quarantined || !boundTo(*cached, actor)) return false;
    auto& state = *cached;
    const auto old = physicsBindings.find(actor->formID);
    if (old != physicsBindings.end() && (old->second.pointer != actor || old->second.runtime != state.runtimeSerial)) return false;
    if (admission == claw::PhysicsAdmission::renewal &&
        (old == physicsBindings.end() || !old->second.active || old->second.names != ordered || old->second.model != model.c_str() ||
            generation < old->second.generation)) return false;
    // Bound the union, including queued registrations, before retaining actors/roots.
    std::vector<RE::Actor*> contexts;
    for (const auto& [id, binding] : physicsBindings) contexts.push_back(binding.pointer);
    for (const auto& [pointer, request] : physicsRegistrationRequests)
        if (std::find(contexts.begin(), contexts.end(), pointer) == contexts.end()) contexts.push_back(pointer);
    if (std::find(contexts.begin(), contexts.end(), actor) == contexts.end() && contexts.size() >= 16) return false;
    auto pin = actors().pinActor(actor);
    if (!pin || nextPhysicsRegistration == std::numeric_limits<std::uint64_t>::max()) return false;
    const auto request = nextPhysicsRegistration++;
    const auto owner = physicsOwner(state);
    const auto ticket = state.physicsAuthority.admit(admission, owner, request);
    if (!ticket) return false;
    physicsRegistrationRequests.insert_or_assign(actor, request);
    if (old != physicsBindings.end()) {
        old->second.ready = false; old->second.observation.invalidate(); // Pending grant cannot publish/append old snapshot.
    }
    const auto id = actor->formID;
    lock.unlock();
    auto apply = [pin = std::move(pin), generation, ordered = std::move(ordered),
        model = std::move(modelName), evidence = std::move(evidenceName),
        expectedSession = std::move(session), ticket = *ticket] {
        std::lock_guard lock(actors().mutex);
        auto* target = pin->actor.get();
        const auto pending = physicsRegistrationRequests.find(target);
        if (pending == physicsRegistrationRequests.end() || pending->second != ticket.request) return;
        auto* cached = actors().find(target->formID);
        auto finish = [&] {
            physicsRegistrationRequests.erase(target);
            if (cached) cached->physicsAuthority.cancel(ticket);
            collectPins();
        };
        if (!physicsSessionAuthorized || !physicsSessionMatches(expectedSession) || ticket.owner.world != currentWorld().epoch || !currentOwner(target) ||
            !cached || cached->quarantined || !boundTo(*cached, target) ||
            cached->runtimeSerial != ticket.owner.runtime || !target->GetActorBase() ||
            (ticket.admission == claw::PhysicsAdmission::initialPopulation && !physicsPopulationEnabled)) { finish(); return; }
        auto& state = *cached;
        collectPins(); // Retire previously released contexts only on this main task.
        if (!observePhysicsContext(target, state)) { state.physicsAuthority.reject(claw::PhysicsRejection::identity); finish(); return; }
        const auto sex = npcSex(target->GetActorBase());
        if (!sex) { state.physicsAuthority.reject(claw::PhysicsRejection::identity); finish(); return; }
        if (!morphProviderAvailable()) { state.physicsAuthority.reject(claw::PhysicsRejection::provider); finish(); return; }
        if (target->GetRace() == actors().beastRace() && target->Is3DLoaded() && target->Get3D(false)) {
            const auto actual = sampleTargetModel(target);
            if (const auto* stamp = state.physicsAuthority.stamp(); stamp && !stamp->loaded) {
                deferPhysicsTargetModel(target->GetFormID()); finish(); return;
            }
            const auto availability = claw::targetModelAvailability(actual.observation);
            if (availability != claw::TargetModelAvailability::ready) {
                if (availability == claw::TargetModelAvailability::missing || availability == claw::TargetModelAvailability::ambiguous)
                    state.physicsAuthority.requireModel(false);
                deferPhysicsTargetModel(target->GetFormID()); finish(); return;
            }
        }
#if defined(CLAW_PHYSICS_MODEL_HEADER)
        const auto& compiled = compiledPhysicsModel(*sex == claw::Sex::female);
        if (compiled.identity != model || compiled.morphs != ordered) {
            SKSE::log::warn("CLAW physics host/model identity or ordered morph names differ from compiled fit");
            state.physicsAuthority.reject(claw::PhysicsRejection::model); finish(); return;
        }
#endif
        if (!state.physicsAuthority.commit(ticket, physicsOwner(state), pending->second)) { finish(); return; }
#if defined(CLAW_TRACE_VR_POSE_ACK)
        SKSE::log::info("CLAW observer registered {:08X} generation={} request={}", target->GetFormID(), generation, ticket.request);
#endif
        physicsRegistrationRequests.erase(target);
        auto previous = physicsBindings.find(target->GetFormID());
        if (ticket.admission == claw::PhysicsAdmission::renewal && previous != physicsBindings.end()) {
            auto& binding = previous->second;
            binding.registration = ticket.request; binding.generation = generation;
#if defined(CLAW_VR_CONTACTS)
            binding.refusedSlot = -1;
            binding.contactFailures = 0;
#endif
            binding.authorityRevision = state.physicsAuthority.revision();
            binding.ready = false; binding.delivered = false;
#if defined(CLAW_PHYSICS_MODEL_HEADER)
            binding.fitPending = false;
#endif
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
            if (binding.poseOffer.captured) discardPhysicsPoseOffer(binding, false);
#endif
            binding.condition.clear(); binding.observation.invalidate(); binding.observation.root = 0;
        } else {
            PhysicsBinding binding;
            binding.actor = target->GetHandle(); binding.pointer = target;
            binding.runtime = state.runtimeSerial; binding.world = ticket.owner.world;
            binding.registration = ticket.request; binding.generation = generation;
            binding.authorityRevision = state.physicsAuthority.revision();
            binding.names = ordered; binding.model = model; binding.evidence = evidence;
            binding.female = *sex == claw::Sex::female;
            physicsBindings.insert_or_assign(target->GetFormID(), std::move(binding));
        }
        observePhysics(target);
    };
    try { currentWorld().tasks->AddTask(std::move(apply)); }
    catch (...) {
        lock.lock();
        const auto pending = physicsRegistrationRequests.find(actor);
        if (pending != physicsRegistrationRequests.end() && pending->second == request) {
            physicsRegistrationRequests.erase(pending);
            if (auto* found = actors().find(id)) found->physicsAuthority.cancel(*ticket);
        }
        return false;
    }
    return true;
}

bool physicsRegister(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation,
    std::vector<RE::BSFixedString> names, RE::BSFixedString model, RE::BSFixedString evidence, RE::BSFixedString expectedSession) {
    return registerPhysics(actor, generation, std::move(names), model, evidence, expectedSession, claw::PhysicsAdmission::renewal);
}
bool physicsRegisterQualified(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation,
    std::vector<RE::BSFixedString> names, RE::BSFixedString model, RE::BSFixedString evidence, RE::BSFixedString expectedSession) {
    return registerPhysics(actor, generation, std::move(names), model, evidence, expectedSession, claw::PhysicsAdmission::qualified);
}
bool physicsRegisterInitial(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation,
    std::vector<RE::BSFixedString> names, RE::BSFixedString model, RE::BSFixedString evidence, RE::BSFixedString expectedSession) {
    return registerPhysics(actor, generation, std::move(names), model, evidence, expectedSession, claw::PhysicsAdmission::initialPopulation);
}
// Explicit session change revokes all registration authorizations atomically.
// It does not assert provider reset or revive cleanup authority for any old ledger.
std::string rotatePhysicsSession(bool authorize, std::string_view expectedSession = {}, std::uint64_t startupWorld = 0) {
    std::unique_lock lock(actors().mutex);
    if (!currentWorld().enabled || !physicsSessionRevision || (!authorize && !physicsSessionMatches(expectedSession))) return {};
    if (startupWorld && (startupWorld != currentWorld().epoch || physicsSessionAuthorized)) return {};
    physicsSessionAuthorized = authorize;
    if (authorize) physicsSessionWorld = currentWorld().epoch.load(); // Issued world is immutable until another explicit begin.
    physicsSessionRevision = physicsSessionRevision == std::numeric_limits<std::uint64_t>::max() ? 0 : physicsSessionRevision + 1;
    physicsPopulationEnabled = false;
    for (const auto& [pointer, request] : physicsRegistrationRequests) {
        auto* state = actors().find(pointer->formID);
        if (state && boundTo(*state, pointer)) state->physicsAuthority.suspend();
    }
    physicsRegistrationRequests.clear();
    for (auto& [id, binding] : physicsBindings) {
        auto* state = actors().find(id);
        if (state && state->runtimeSerial == binding.runtime && boundTo(*state, binding.pointer))
            state->physicsAuthority.suspend();
        binding.active = false; binding.ready = false; binding.observation.invalidate();
    }
    auto token = physicsSessionToken();
    lock.unlock();
    queuePinCollection();
    return token;
}
RE::BSFixedString ordinaryContactWorld(RE::StaticFunctionTag*) {
#if defined(CLAW_VR_CONTACTS)
    if (currentWorld().vr && currentWorld().enabled && claw::vr::providerAvailable()) {
        const auto epoch = currentWorld().epoch.load();
        if (epoch) return RE::BSFixedString(std::to_string(epoch));
    }
#endif
    return {};
}
RE::BSFixedString beginOrdinaryContactWorld(RE::StaticFunctionTag*, RE::BSFixedString expected) {
    const auto epoch = currentWorld().epoch.load();
    if (epoch && !expected.empty() && std::to_string(epoch) == expected.c_str() && ordinaryContactWorld(nullptr) == expected)
        return RE::BSFixedString(rotatePhysicsSession(true, {}, epoch));
    return {};
}
RE::BSFixedString physicsBeginSession(RE::StaticFunctionTag*) {
#if defined(CLAW_VR_CONTACTS)
    if (!currentWorld().vr || !claw::vr::providerAvailable()) return {};
#endif
    return RE::BSFixedString(rotatePhysicsSession(true));
}
RE::BSFixedString physicsEndSession(RE::StaticFunctionTag*, RE::BSFixedString expectedSession) {
    return RE::BSFixedString(rotatePhysicsSession(false, expectedSession.c_str()));
}
RE::BSFixedString physicsSession(RE::StaticFunctionTag*) {
    std::lock_guard lock(actors().mutex); return RE::BSFixedString(physicsSessionToken());
}
bool physicsSetPopulation(RE::StaticFunctionTag*, bool optIn, RE::BSFixedString expectedSession) {
    std::lock_guard lock(actors().mutex);
    if (!physicsSessionMatches(expectedSession.c_str()) || (optIn && !physicsSessionAuthorized)) return false;
    physicsPopulationEnabled = optIn;
    return true; // Never clears per-runtime tombstones.
}

void physicsUnregister(RE::StaticFunctionTag*, RE::Actor* actor, bool retainForCleanup, RE::BSFixedString expectedSession) {
    if (!actor) return;
    std::unique_lock lock(actors().mutex);
    if (!physicsSessionMatches(expectedSession.c_str())) return;
    physicsRegistrationRequests.erase(actor);
    auto* state = actors().find(actor->formID);
    if (state && boundTo(*state, actor)) state->physicsAuthority.suspend();
    const auto found = physicsBindings.find(actor->formID);
    if (found != physicsBindings.end() && found->second.pointer == actor) {
        if (retainForCleanup) { found->second.active = false; found->second.ready = false; }
        else physicsBindings.erase(found);
    }
    lock.unlock();
    queuePinCollection(); // Sticky cheap authority survives; root release stays on main task.
}

// Borrowed under mutex. Identity alone never authorizes publication or cleanup.
struct BoundPhysics {
    PhysicsBinding& binding;
    const claw::PhysicsAuthority& authority;
    claw::PhysicsOwner owner;
};
std::optional<BoundPhysics> boundPhysics(RE::Actor& actor) {
    const auto found = physicsBindings.find(actor.formID);
    if (found == physicsBindings.end() || found->second.pointer != &actor || found->second.world != currentWorld().epoch) return {};
    const auto* state = actors().readableState(&actor);
    if (!state || state->runtimeSerial != found->second.runtime) return {};
    return BoundPhysics{found->second, state->physicsAuthority, physicsOwner(*state)};
}

bool physicsActorCurrent(RE::StaticFunctionTag*, RE::Actor* actor) {
    if (!actor || !currentWorld().enabled) return false;
    std::lock_guard lock(actors().mutex);
    const auto current = boundPhysics(*actor);
    return current && current->authority.cleanupAllowed(current->owner);
}

PhysicsBinding* findPhysicsSnapshot(RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    if (!currentWorld().enabled || !actor || snapshot <= 0) return nullptr;
    const auto current = boundPhysics(*actor);
    if (!current) return nullptr;
    auto& [binding, authority, owner] = *current;
    return binding.ready && binding.generation == generation && binding.snapshot == static_cast<std::uint32_t>(snapshot) &&
        authority.publishable(owner, binding.authorityRevision) ? &binding : nullptr;
}

const PhysicsBinding* physicsSnapshot(RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    const auto* binding = findPhysicsSnapshot(actor, generation, snapshot);
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (binding && !binding->poseOffer.readable()) return nullptr;
#endif
    return binding;
}

bool physicsClaimSnapshot(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    std::lock_guard lock(actors().mutex);
    auto* binding = findPhysicsSnapshot(actor, generation, snapshot);
    if (!binding || binding->delivered) return false;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (binding->poseOffer.captured) {
        const auto now = std::chrono::steady_clock::now();
        if (!binding->poseOffer.claim(now)) return false;
#if defined(CLAW_TRACE_VR_POSE_ACK)
        if (binding->poseReceipt) binding->poseReceipt->claimed = now;
        SKSE::log::info("CLAW pose claim actor={:08X} token={} age={} us", actor->GetFormID(), snapshot,
            std::chrono::duration_cast<std::chrono::microseconds>(now - *binding->poseOffer.captured).count());
#endif
    }
#endif
    return true;
}

void physicsCancelSnapshot(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation,
        std::int32_t snapshot, bool helperBusy) {
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (!actor || snapshot <= 0) return;
    std::lock_guard lock(actors().mutex);
    const auto found = physicsBindings.find(actor->formID);
    if (found == physicsBindings.end()) return;
    auto& binding = found->second;
    // Release the exact claim even if the actor's lifecycle made it unreadable.
    if (binding.pointer != actor || binding.world != currentWorld().epoch || binding.generation != generation ||
        binding.snapshot != static_cast<std::uint32_t>(snapshot) || !binding.poseOffer.claimed) return;
#if defined(CLAW_TRACE_VR_POSE_ACK)
    SKSE::log::info("CLAW pose cancel actor={:08X} token={} busy={} ready={}", actor->GetFormID(), snapshot, helperBusy, binding.ready);
#endif
    if (helperBusy && binding.ready) binding.poseOffer.claimed = false;
    else discardPhysicsPoseOffer(binding, false);
#else
    (void)actor; (void)generation; (void)snapshot; (void)helperBusy;
#endif
}

bool physicsConditionCurrent(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString condition, RE::BSFixedString expectedSession) {
    if (!actor) return false;
    std::lock_guard lock(actors().mutex);
    if (!physicsSessionMatches(expectedSession.c_str())) return false;
    const auto current = boundPhysics(*actor);
    if (!current) return false;
    const auto& [binding, authority, owner] = *current;
    if (!binding.active || authority.pending()) return false;
    // Papyrus identifiers are interned without regard to case. In particular
    // "ready" can arrive as "Ready". Keep BSFixedString comparison semantics
    // for lifecycle names only. Session and model identities remain exact.
#if defined(CLAW_TRACE_VR_POSE_ACK)
    SKSE::log::info("CLAW lifecycle receipt {:08X} name={} state={} renewable={}",
        actor->GetFormID(), condition.c_str(), binding.condition, authority.renewable(owner));
#endif
    if (condition == "renew" || condition == "ready")
        return binding.condition == "waiting" && authority.renewable(owner);
    return condition == std::string_view(binding.condition) && (authority.rejected() ||
        ((condition == "human" || condition == "unloaded") && authority.renewable(owner)));
}

bool physicsSnapshotCurrent(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    std::lock_guard lock(actors().mutex); return physicsSnapshot(actor, generation, snapshot) != nullptr;
}
bool physicsRefitPending(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t previousSnapshot) {
    if (!actor || !currentWorld().enabled || previousSnapshot < 0) return false;
    std::lock_guard lock(actors().mutex);
    const auto found = physicsBindings.find(actor->formID);
    auto* state = actors().find(actor->formID);
    return state && state->physicsAuthority.publishable(physicsOwner(*state), found == physicsBindings.end() ? 0 : found->second.authorityRevision) &&
        found != physicsBindings.end() && found->second.pointer == actor && found->second.world == currentWorld().epoch &&
        found->second.active && !found->second.ready && found->second.generation == generation &&
        found->second.snapshot == static_cast<std::uint32_t>(previousSnapshot) && found->second.condition.empty();
}
#if defined(CLAW_PHYSICS_MODEL_HEADER)
std::array<float, 7> capsuleGeometry(const claw::physics::Capsule& cap) {
    return {static_cast<float>(cap.p1[0]), static_cast<float>(cap.p1[1]), static_cast<float>(cap.p1[2]),
        static_cast<float>(cap.p2[0]), static_cast<float>(cap.p2[1]), static_cast<float>(cap.p2[2]), static_cast<float>(cap.radius)};
}
#endif

#if defined(CLAW_TRACE_VR_POSE_ACK)
template <class NumberRange>
void writePoseArray(std::ostream& out, const NumberRange& values) {
    out << '[';
    bool first = true;
    for (const auto value : values) {
        if (!first) out << ',';
        first = false;
        out << value;
    }
    out << ']';
}

std::string physicsPoseAckJson(RE::FormID actor, const PhysicsBinding& binding, const PhysicsPoseReceipt& receipt,
        bool delta, std::chrono::steady_clock::time_point acknowledged) {
    const auto micros = [](auto stamp) { return std::chrono::duration_cast<std::chrono::microseconds>(stamp.time_since_epoch()).count(); };
    const auto route = binding.poseRoute.value_or(claw::PhysicsContactRoute::stock);
    const auto& compiled = compiledPhysicsModel(binding.female, route);
    const auto& support = compiledPhysicsPose(binding.female, route);
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(std::numeric_limits<double>::max_digits10) << std::boolalpha
        << "{\"schema\":\"claw-posed-vr-ack/1\",\"actor\":" << actor << ",\"generation\":" << binding.generation
        << ",\"world\":" << binding.world << ",\"registration\":" << binding.registration
        << ",\"token\":" << binding.snapshot << ",\"previousToken\":" << binding.poseBaseSnapshot
        << ",\"model\":" << claw::jsonString(compiled.identity) << ",\"female\":" << binding.female
        << ",\"application\":\"" << (delta ? "delta" : "full") << '"'
        << ",\"capturedUs\":" << micros(receipt.pose.captured) << ",\"computedUs\":" << micros(receipt.computed)
        << ",\"publishedUs\":" << micros(receipt.published) << ",\"claimedUs\":" << micros(receipt.claimed)
        << ",\"acknowledgedUs\":" << micros(acknowledged)
        << ",\"weight\":" << binding.observation.publishedWeight << ",\"morphs\":[";
    for (std::size_t i = 0; i < binding.names.size(); ++i) {
        if (i) out << ',';
        out << "{\"name\":" << claw::jsonString(binding.names[i]) << ",\"value\":" << binding.observation.published[i] << '}';
    }
    out << "],\"origin\":";
    writePoseArray(out, receipt.pose.origin);
    out << ",\"bones\":[";
    for (std::size_t i = 0; i < support.bones.size(); ++i) {
        if (i) out << ',';
        out << "{\"name\":" << claw::jsonString(support.bones[i]) << ",\"world\":";
        writePoseArray(out, receipt.pose.world[i]);
#if defined(CLAW_VR_CONTACTS)
        out << ",\"scale\":" << receipt.pose.scales[i];
#endif
        out << ",\"worldToBone\":";
        writePoseArray(out, receipt.pose.worldToBone[i]);
        out << '}';
    }
    std::vector<std::int32_t> active;
    for (std::size_t i = 0; i < compiled.slots.size(); ++i)
        if (compiled.slots[i].active) active.push_back(static_cast<std::int32_t>(i));
    out << "],\"changedSlots\":";
    writePoseArray(out, binding.poseBaseSnapshot ? binding.poseChangedSlots : active);
    out << ",\"capsules\":[";
    bool first = true;
    for (const auto slot : delta ? binding.poseChangedSlots : active) {
        const auto geometry = capsuleGeometry(binding.capsules[slot]);
        if (!std::ranges::all_of(geometry, [](float value) { return std::isfinite(value); }) || geometry.back() <= 0)
            throw std::invalid_argument("Invalid capsule request in pose acknowledgment");
        if (!first) out << ',';
        first = false;
        // Same owned index range as the generated CLAWPhysicsData.ColliderIndex.
        out << "{\"slot\":" << slot << ",\"colliderIndex\":" << (0x434C0000 + slot)
            << ",\"node\":" << claw::jsonString(compiled.slots[slot].node) << ",\"geometry\":";
        writePoseArray(out, geometry);
        out << '}';
    }
    out << "]}";
    return std::move(out).str();
}
#endif

void acknowledgePhysicsSnapshot(RE::Actor* actor, std::int32_t generation, std::int32_t snapshot,
        std::optional<bool> poseDelta = std::nullopt) {
#if defined(CLAW_TRACE_VR_POSE_ACK)
    std::string evidence;
#endif
    {
        std::lock_guard lock(actors().mutex);
        if (!physicsSnapshot(actor, generation, snapshot)) return;
        auto& binding = physicsBindings.at(actor->formID);
        if (binding.delivered || poseDelta.has_value() != (binding.poseBaseSnapshot != 0)) return;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
        if (binding.poseOffer.captured) {
            binding.capsules = std::move(binding.offeredCapsules);
            binding.poseOffer = {};
        }
#endif
        binding.delivered = true;
#if defined(CLAW_TRACE_VR_POSE_ACK)
        if (auto receipt = std::exchange(binding.poseReceipt, std::nullopt);
                receipt && (poseDelta.has_value() || !binding.poseBaseSnapshot)) {
            const auto acknowledged = std::chrono::steady_clock::now();
            try { evidence = physicsPoseAckJson(actor->formID, binding, *receipt, poseDelta.value_or(false), acknowledged); }
            catch (const std::exception& error) { SKSE::log::warn("CLAW pose ACK trace omitted: {}", error.what()); }
        }
#endif
    }
#if defined(CLAW_TRACE_VR_POSE_ACK)
    if (!evidence.empty()) {
        SKSE::log::info("CLAW posed VR ACK {}", evidence);
        spdlog::default_logger()->flush(); // The owned run consumes ACKs before the process exits.
    }
#endif
}

void physicsAcknowledge(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    acknowledgePhysicsSnapshot(actor, generation, snapshot);
}
void physicsAcknowledgePose(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot, bool delta) {
    acknowledgePhysicsSnapshot(actor, generation, snapshot, delta);
}
void physicsAcknowledgeLifecycle(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString condition) {
    if (!actor) return;
    std::lock_guard lock(actors().mutex);
    const auto found = physicsBindings.find(actor->formID);
    if (found != physicsBindings.end() && found->second.pointer == actor && found->second.world == currentWorld().epoch &&
        condition == std::string_view(found->second.condition)) found->second.delivered = true;
}
std::vector<float> physicsValues(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    std::lock_guard lock(actors().mutex);
    const auto* binding = physicsSnapshot(actor, generation, snapshot);
    return binding ? binding->observation.published : std::vector<float>{};
}
float physicsWeight(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    std::lock_guard lock(actors().mutex);
    const auto* binding = physicsSnapshot(actor, generation, snapshot);
    return binding ? binding->observation.publishedWeight : -1.0F;
}
std::vector<std::int32_t> physicsPoseChangedSlots(RE::StaticFunctionTag*, RE::Actor* actor,
        std::int32_t generation, std::int32_t snapshot, std::int32_t previousSnapshot) {
    if (previousSnapshot <= 0) return {};
    std::lock_guard lock(actors().mutex);
    const auto* binding = physicsSnapshot(actor, generation, snapshot);
    if (!binding || binding->poseBaseSnapshot != static_cast<std::uint32_t>(previousSnapshot)) return {};
    return binding->poseChangedSlots;
}
std::vector<float> physicsCapsule(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot, std::int32_t slot) {
    std::lock_guard lock(actors().mutex);
    const auto* binding = physicsSnapshot(actor, generation, snapshot);
#if defined(CLAW_TRACE_VR_POSE_ACK)
    if (!binding || slot < 0) SKSE::log::info("CLAW pose unavailable generation={} token={} slot={}", generation, snapshot, slot);
#endif
#if defined(CLAW_PHYSICS_MODEL_HEADER)
    if (!binding || slot < 0) return {};
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    const auto& capsules = binding->poseOffer.captured ? binding->offeredCapsules : binding->capsules;
    const auto route = binding->poseRoute.value_or(claw::PhysicsContactRoute::stock);
#else
    const auto& capsules = binding->capsules;
    const auto route = claw::PhysicsContactRoute::stock;
#endif
    const auto& compiled = compiledPhysicsModel(binding->female, route);
    const auto index = static_cast<std::size_t>(slot);
    if (index >= capsules.size() || index >= compiled.slots.size() || !compiled.slots[index].active) return {};
#if defined(CLAW_TRACE_VR_POSE_ACK)
    if (index < 3 || index % 16 == 0 || index + 1 == capsules.size())
        SKSE::log::info("CLAW pose get actor={:08X} token={} index={} radius={}", actor->GetFormID(), snapshot, index, capsules[index].radius);
#endif
    const auto geometry = capsuleGeometry(capsules[index]);
    return {geometry.begin(), geometry.end()};
#else
    (void)binding; (void)slot;
    return {};
#endif
}
// Validate a saved map against the pinned layout, including every inactive
// index. Neither a changed alias nor a provider reset can silently discard it.
std::int32_t beginContactTransfer(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation,
        std::int32_t token, std::int32_t previous, std::vector<RE::BSFixedString> nodes, std::vector<bool> ledger) {
#if defined(CLAW_VR_CONTACTS)
    using Transfer = claw::vr::ContactTransfer;
    const auto refused = [&](std::string_view reason) {
        SKSE::log::warn("CLAW contacts refused actor={:08X} generation={} token={} reason={}",
            actor ? actor->GetFormID() : 0, generation, token, reason);
        return 0;
    };
    if (!currentWorld().vr || !actor || generation < 0 || token < 0 || previous < 0 ||
        nodes.size() != Transfer::slots || ledger.size() != nodes.size()) return refused("arguments");
    std::lock_guard lock(actors().mutex);
    auto current = boundPhysics(*actor);
    if (!current || !currentWorld().enabled || !current->authority.cleanupAllowed(current->owner)) return refused("owner");
    auto& binding = current->binding;
    if (!binding.poseRoute || binding.transfer) return refused(binding.transfer ? "ticket-busy" : "route");
    if (token && (physicsSnapshot(actor, generation, token) != &binding || !binding.poseOffer.claimed ||
        binding.offeredCapsules.size() != nodes.size())) return refused("offer");
    const auto& layout = compiledPhysicsModel(binding.female, *binding.poseRoute).slots;
    const auto map = Transfer::readMap(layout, nodes, ledger);
    if (!map) return refused("receiver-map");
    const auto& saved = map->accepted;
    auto selected = saved;
    if (token)
        for (std::size_t i = 0; i < layout.size(); ++i) selected[i] = layout[i].active;
    auto mode = token ? Transfer::Mode::full : Transfer::Mode::remove;
    if (token && map->complete && previous && binding.poseBaseSnapshot == static_cast<std::uint32_t>(previous)) {
        if (!Transfer::selectChanges(binding.poseChangedSlots, saved, selected)) return refused("delta");
        mode = Transfer::Mode::delta;
    }
    static std::int32_t next = 1;
    if (next == std::numeric_limits<std::int32_t>::max()) return refused("ticket-limit");
    binding.transfer = std::make_shared<Transfer>(next++, generation, token, mode, saved, selected, binding.refusedSlot);
    return binding.transfer->id;
#else
    return 0;
#endif
}

// Poll from the serialized alias. Never retain an actor or VM stack in a
// callback. Recheck the graph before every group and record any late replies
// before aborting. A missing ticket is unknown, never an empty ledger.
std::vector<std::int32_t> advanceContacts(RE::StaticFunctionTag*, RE::BGSRefAlias* alias,
        RE::Actor* actor, std::int32_t ticket, bool authorized) {
#if defined(CLAW_VR_CONTACTS)
    if (!actor || !alias || ticket <= 0) return {-1};
    auto* vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
    auto* root = actor->Is3DLoaded() ? actor->Get3D(false) : nullptr;
    std::vector<claw::vr::ProviderCall> calls;
    std::shared_ptr<claw::vr::ContactBatch> batch;
    bool append{};
    {
        std::lock_guard lock(actors().mutex);
        auto current = boundPhysics(*actor);
        if (!current || !current->binding.transfer || current->binding.transfer->id != ticket) {
            SKSE::log::warn("CLAW contacts lost ticket actor={:08X} id={}", actor->GetFormID(), ticket);
            return {-1};
        }
        auto& binding = current->binding;
        auto& work = *binding.transfer;
        const auto token = work.token;
        bool live = authorized && vm && root && currentWorld().enabled && currentWorld().vr &&
            binding.poseRoute && current->authority.cleanupAllowed(current->owner);
        if (live && token) {
            const auto* base = actor->GetActorBase();
            live = alias->GetActorReference() == actor && base && actors().beastRace() &&
                actor->GetRace() == actors().beastRace() &&
                base->GetSex() == (binding.female ? RE::SEX::kFemale : RE::SEX::kMale) &&
                physicsSnapshot(actor, work.generation, token) == &binding && binding.poseOffer.claimed &&
                binding.offeredCapsules.size() == claw::vr::ContactTransfer::slots &&
                actor->loadedData && actor->loadedData->data3D.get() == root &&
                reinterpret_cast<std::uintptr_t>(root) == binding.observation.root;
        }
        if (work.pending) {
            const auto replies = work.pending->collect();
            if (replies.empty()) return {};
#if defined(CLAW_TRACE_VR_POSE_ACK)
            SKSE::log::info("CLAW contacts replies actor={:08X} id={} token={} append={} confirmed={} declined={} unknown={}",
                actor->GetFormID(), ticket, token, work.append(), std::count(replies.begin(), replies.end(), 1),
                std::count(replies.begin(), replies.end(), 0), std::count_if(replies.begin(), replies.end(), [](auto v) { return v < 0; }));
#endif
            const auto retries = work.retryCount();
            using Permission = claw::vr::ContactTransfer::Permission;
            const bool hiding = token && binding.condition == "hiding";
            work.accept(replies, !live ? Permission::revoked : hiding ? Permission::settle : Permission::advance);
            if (hiding) binding.ready = false; // The next main-task pass starts cleanup.
            if ((work.failed || work.retryCount() != retries) &&
                (binding.contactFailures < 3 || binding.contactFailures % 32 == 0)) {
                const auto accepted = std::count(replies.begin(), replies.end(), 1);
                const auto declined = std::count(replies.begin(), replies.end(), 0);
                const auto slot = work.failed ? work.failedSlot : work.group().front();
                SKSE::log::info("CLAW contacts {} actor={:08X} id={} token={} operation={} slot={} reason={} confirmed={} declined={} unknown={} live={} reserved={} retries={}",
                    work.failed ? "failed" : "waiting", actor->GetFormID(), ticket, token, work.operation(), slot,
                    work.failed ? work.failure : "declined", accepted, declined, replies.size() - accepted - declined,
                    live, std::count(work.ledger.begin(), work.ledger.end(), true), work.retryCount());
            }
            work.pending.reset();
        }
        if (!live && !work.failed) {
            SKSE::log::warn("CLAW contacts revoked actor={:08X} id={} token={} authorized={}", actor->GetFormID(), ticket, token, authorized);
            work.fail("revoked");
        }
        if (work.waiting(claw::vr::ContactTransfer::Clock::now())) return {};
        if (!work.done()) {
            const auto& layout = compiledPhysicsModel(binding.female, *binding.poseRoute).slots;
            append = work.append();
            for (auto slot : work.group()) {
                const RE::BSFixedString node{layout[slot].node.c_str()};
                const auto value = append ? binding.offeredCapsules[slot] : claw::physics::Capsule{};
                const bool found = root->GetObjectByName(node) != nullptr;
                if (!found || (append && !(value.radius > 0.0))) {
                    work.fail(found ? "radius" : "node", slot);
                    SKSE::log::warn("CLAW contacts invalid actor={:08X} id={} slot={} reason={}",
                        actor->GetFormID(), ticket, slot, work.failure);
                    break;
                }
                calls.push_back({node, slot, value});
            }
        }
        if (work.done()) {
            if (work.failed) {
                if (work.append() && work.failure == "declined") binding.refusedSlot = work.failedSlot;
                ++binding.contactFailures;
            } else if (token && (binding.contactFailures || work.retryCount())) {
                SKSE::log::info("CLAW contacts recovered actor={:08X} id={} token={} failures={} retries={}",
                    actor->GetFormID(), ticket, token, binding.contactFailures, work.retryCount());
                binding.contactFailures = 0;
                binding.refusedSlot = -1;
            }
            auto results = work.output();
            binding.transfer.reset();
            return results;
        }
        batch = work.pending = std::make_shared<claw::vr::ContactBatch>(calls.size());
    }
    claw::vr::sendCalls(*vm, actor, batch, calls, append);
    return {};
#else
    return {-1};
#endif
}

// Only native observer ownership ends at a world boundary. The provider
// can retain its own containers. Keep every saved slot for full replacement.
RE::BSFixedString beginLoadedPlayerWorld(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString expected,
        std::vector<RE::BSFixedString> nodes, std::vector<bool> ledger) {
#if defined(CLAW_VR_CONTACTS)
    if (!actor || actor != RE::PlayerCharacter::GetSingleton() || expected.empty() ||
        ordinaryContactWorld(nullptr) != expected) return {};
    std::lock_guard lock(actors().mutex);
    const auto epoch = currentWorld().epoch.load();
    if (!epoch || std::to_string(epoch) != expected.c_str() || physicsSessionWorld == epoch ||
        physicsSessionAuthorized || !physicsBindings.empty() || !physicsRegistrationRequests.empty()) return {};
    const auto* base = actor->GetActorBase();
    if (!base || (base->GetSex() != RE::SEX::kFemale && base->GetSex() != RE::SEX::kMale)) return {};
    const bool female = base->GetSex() == RE::SEX::kFemale;
    if (!humanPlayerWithoutReceivers(actor, female) || !actor->GetRace()->HasKeywordString("ActorTypeNPC")) return {};
    if (nodes.size() != claw::vr::ContactTransfer::slots || ledger.size() != nodes.size()) return {};
    if (std::any_of(ledger.begin(), ledger.end(), [](bool held) { return held; })) {
        const auto& layout = compiledPhysicsModel(female, claw::PhysicsContactRoute::playerAlias);
        const auto saved = claw::vr::ContactTransfer::readMap(layout.slots, nodes, ledger);
        if (!saved || !saved->complete) return {};
    } else if (std::any_of(nodes.begin(), nodes.end(), [](const auto& node) { return !node.empty(); })) return {};
    return RE::BSFixedString(rotatePhysicsSession(true, {}, epoch));
#else
    // The same quest scripts ship with both VR choices. Standard never adopts a ledger.
    (void)actor; (void)expected; (void)nodes; (void)ledger;
    return {};
#endif
}

bool contactRigAbsent(RE::StaticFunctionTag*, RE::Actor* actor) {
#if defined(CLAW_VR_CONTACTS)
    if (!actor || actor != RE::PlayerCharacter::GetSingleton()) return false;
    std::lock_guard lock(actors().mutex);
    auto current = boundPhysics(*actor);
    // A newly bound human has no pose route until its first wolf snapshot.
    if (!current || current->binding.condition != "human" || current->binding.transfer ||
        (current->binding.poseRoute && current->binding.poseRoute != claw::PhysicsContactRoute::playerAlias) ||
        !current->authority.cleanupAllowed(current->owner) ||
        !humanPlayerWithoutReceivers(actor, current->binding.female)) return false;
#if defined(CLAW_TRACE_VR_POSE_ACK)
    SKSE::log::info("CLAW player contacts dormant, live graph has no receivers");
#endif
    return true;
#else
    return false;
#endif
}

// A claimed VR offer carries the complete projection. Empty entries mark
// inactive slots. The host remembers this exact mapping until scoped removal.
std::vector<RE::BSFixedString> physicsContactNodes(RE::StaticFunctionTag*, RE::Actor* actor,
        std::int32_t generation, std::int32_t snapshot) {
    std::vector<RE::BSFixedString> nodes;
#if defined(CLAW_VR_CONTACTS)
    std::lock_guard lock(actors().mutex);
    const auto* binding = physicsSnapshot(actor, generation, snapshot);
    if (!currentWorld().vr || !binding || !binding->poseOffer.claimed || !binding->poseRoute) return {};
    const auto& layout = compiledPhysicsModel(binding->female, *binding->poseRoute);
    nodes.reserve(layout.slots.size());
    for (const auto& slot : layout.slots) nodes.emplace_back(slot.active ? slot.node.c_str() : "");
#endif
    return nodes;
}
RE::BSFixedString physicsModel(RE::StaticFunctionTag*) {
#if defined(CLAW_PHYSICS_MODEL_HEADER)
    return RE::BSFixedString(compiledPhysicsModel(false).identity);
#else
    return {};
#endif
}
} // namespace

void registerPhysicsPapyrus(RE::BSScript::IVirtualMachine* vm) {
    vm->RegisterFunction("RegisterActor", "CLAWPhysicsNative", physicsRegister);
    vm->RegisterFunction("RegisterQualifiedActor", "CLAWPhysicsNative", physicsRegisterQualified);
    vm->RegisterFunction("RegisterInitialActor", "CLAWPhysicsNative", physicsRegisterInitial);
    vm->RegisterFunction("GetSessionToken", "CLAWPhysicsNative", physicsSession);
    vm->RegisterFunction("OrdinaryContactWorld", "CLAWPhysicsNative", ordinaryContactWorld);
    vm->RegisterFunction("BeginOrdinaryContactWorld", "CLAWPhysicsNative", beginOrdinaryContactWorld);
    vm->RegisterFunction("BeginLoadedPlayerWorld", "CLAWPhysicsNative", beginLoadedPlayerWorld);
    vm->RegisterFunction("GetContactNodes", "CLAWPhysicsNative", physicsContactNodes);
    vm->RegisterFunction("BeginContactTransfer", "CLAWPhysicsNative", beginContactTransfer);
    vm->RegisterFunction("AdvanceContacts", "CLAWPhysicsNative", advanceContacts);
    vm->RegisterFunction("ContactRigAbsent", "CLAWPhysicsNative", contactRigAbsent);
    vm->RegisterFunction("BeginSessionToken", "CLAWPhysicsNative", physicsBeginSession);
    vm->RegisterFunction("EndSession", "CLAWPhysicsNative", physicsEndSession);
    vm->RegisterFunction("ConditionCurrent", "CLAWPhysicsNative", physicsConditionCurrent);
    vm->RegisterFunction("SetPopulationEnabled", "CLAWPhysicsNative", physicsSetPopulation);
    vm->RegisterFunction("UnregisterActor", "CLAWPhysicsNative", physicsUnregister);
    vm->RegisterFunction("ActorCurrent", "CLAWPhysicsNative", physicsActorCurrent);
    vm->RegisterFunction("SnapshotCurrent", "CLAWPhysicsNative", physicsSnapshotCurrent);
    vm->RegisterFunction("ClaimSnapshot", "CLAWPhysicsNative", physicsClaimSnapshot);
    vm->RegisterFunction("CancelSnapshot", "CLAWPhysicsNative", physicsCancelSnapshot);
    vm->RegisterFunction("GetPoseChangedSlots", "CLAWPhysicsNative", physicsPoseChangedSlots);
    vm->RegisterFunction("RefitPending", "CLAWPhysicsNative", physicsRefitPending);
    vm->RegisterFunction("AcknowledgeSnapshot", "CLAWPhysicsNative", physicsAcknowledge);
    vm->RegisterFunction("AcknowledgePoseSnapshot", "CLAWPhysicsNative", physicsAcknowledgePose);
    vm->RegisterFunction("AcknowledgeLifecycle", "CLAWPhysicsNative", physicsAcknowledgeLifecycle);
    vm->RegisterFunction("GetValues", "CLAWPhysicsNative", physicsValues);
    vm->RegisterFunction("GetWeight", "CLAWPhysicsNative", physicsWeight);
    vm->RegisterFunction("GetCapsule", "CLAWPhysicsNative", physicsCapsule);
    vm->RegisterFunction("GetModelIdentity", "CLAWPhysicsNative", physicsModel);
}

} // namespace claw::runtime
