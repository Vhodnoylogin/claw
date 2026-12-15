// Own implementation. Engine access and every SKEE write/read run in SKSE tasks.
#include "claw/Preset.h"
#include "claw/RequestOwnership.h"
#include "claw/MorphLink.h"
#include "claw/HumanTraits.h"
#include "claw/MorphRuleSerialization.h"
#include "claw/MorphOwnership.h"
#include "claw/PhysicsObserver.h"
#include "claw/PhysicsAuthority.h"
#include "claw/PhysicsAliasAssets.h"
#include "claw/MorphProfiles.h"
#include "claw/BodyFamilyBindings.h"
#include "claw/SourceBootstrapPolicy.h"
#include "claw/RuntimeSupport.h"
#include "claw/VRBodyState.h"
#include "claw/WorldStartPolicy.h"
#if defined(CLAW_PHYSICS_MODEL_HEADER)
#include "claw/PhysicsFit.h"
#include CLAW_PHYSICS_MODEL_HEADER
#endif
#include <IPluginInterface.h>  // official pinned external API, never vendored
#include "claw/Appearance.h"
#include "claw/TargetModelAvailability.h"
#include "claw/CoatMatrix.h"
#include "claw/VRPlayerBodyRoute.h"
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
#include <RE/T/TESEquipEvent.h>
#endif
#if defined(CLAW_OBODY_API_HEADER)
#include CLAW_OBODY_API_HEADER // Official public protocol, optional external SDK.
#endif
#include <spdlog/sinks/basic_file_sink.h>
#include <atomic>
#include <array>
#include <chrono>
#include <condition_variable>
#include <cmath>
#include <cstring>
#include <deque>
#include <filesystem>
#include <fstream>
#include <exception>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <random>
#include <set>
#include <thread>
#include <utility>
#if defined(CLAW_TRACE_VR_POSE_ACK)
#if !defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
#error VR pose ACK tracing requires the generated posed VR model.
#endif
#include <iomanip>
#include <locale>
#include <sstream>
#endif

#ifdef interface
#undef interface
#endif

#if !defined(ENABLE_SKYRIM_SE) || !defined(ENABLE_SKYRIM_AE) || !defined(ENABLE_SKYRIM_VR) || !defined(HAS_SKYRIM_MULTI_TARGETING)
#error The universal CLAW DLL requires CommonLib SE, AE and VR multi-targeting together.
#endif

namespace {
// One binary uses CommonLib's runtime-selected relocations, virtual dispatch,
// object-layout accessors and Papyrus bindings. This explicit candidate list is
// a load boundary, not a claim that all listed engines passed game tests.
const claw::RuntimeTarget* runtimeTarget(const SKSE::QueryInterface* skse) {
    return skse ? claw::runtimeTargetFromQuery(skse->RuntimeVersion(), skse->SKSEVersion(), skse->IsEditor()) : nullptr;
}

// CommonLib 3.7 enumerates references; 9.1 enumerates nullable pointers.
RE::Actor* highActorPointer(RE::Actor* actor) { return actor; }
RE::Actor* highActorPointer(RE::Actor& actor) { return &actor; }

enum class Status : std::int32_t {
    unknown = 0, pending = 1, applied = 2, unloaded = 3,
    error = 4, human = 5, cleared = 6, providerUnavailable = 7
};
struct ActorPin {
    explicit ActorPin(RE::Actor* value, std::uint64_t number) : actor(value), serial(number) {}
    RE::NiPointer<RE::Actor> actor;
    std::uint64_t serial;
};
using Pin = std::shared_ptr<ActorPin>;
struct State {
    std::uint64_t identity{};
    std::string preset;
    claw::Sex sex{};
    bool suppressed{};
    claw::MorphLink link;
    claw::HumanTraits humanTraits;
    std::string humanTraitWarning; // Transient diagnostic; availability is persisted separately.
    claw::Morphs cache;
    Status status{Status::pending};
    std::string error;
    std::uintptr_t lastRoot{};
    std::unique_ptr<claw::VRBodyState> vrBody; // VR player only; pure transient policy, no engine references.
    RE::VMHandle vmHandle{};
    float lastWeight{-1};
    float humanWeight{-1}, beastWeight{-1}; // Last observed normalized NPC property, never an input override.
    bool dirty{true};
    RE::ActorHandle runtimeHandle; // Weak engine witness; created/resolved only in tasks.
    RE::Actor* runtimePointer{}; // Cached comparison only, never dereferenced by getters.
    std::uint64_t runtimeSerial{}; // Fresh after load; never serialized.
    claw::RequestBinding latestRequest; // Non-owning, process-local terminal request witness.
    claw::RequestBinding latestCoatRequest; // Coat admission/error cannot replace the body policy's request.
    claw::PhysicsAuthority physicsAuthority; // Transient tombstone; survives observer unregister/replacement.
    bool quarantined{};
    // Optional source bootstrap lease: deliberately transient, never restored.
    bool adoptedDefault{}, firstSeenBeast{}, observedHuman{}, sourceRevoked{};
    bool sourceAdvertised{}, sourceValidationPending{}, sourceReady{}, sourceClaimed{};
    std::uint32_t sourceToken{};
    std::uint64_t sourceWorld{}, sourceRuntime{};
    std::uint64_t sourceProviderEpoch{};
    std::uintptr_t defaultRoot{}, sourceRoot{};
    claw::Sex sourceSex{};
    std::string sourceProfile;
};

constexpr std::uint32_t serializationID = 0x444C5743; // CWLD, exclusive to this companion
constexpr std::uint32_t sessionRecord = 0x534C5743;
constexpr std::uint32_t actorRecord = 0x414C5743;
constexpr std::size_t maxActors = 8192;
constexpr float epsilon = 0.0001F;
claw::Catalog catalog;
claw::MorphProfileCatalog morphProfiles;
claw::BodyFamilyBindings bodyFamilyBindings;
std::set<RE::FormID> bodyBindingWarnings; // Bounded diagnostics; never selects or persists a family.
std::map<RE::FormID, State> states;
claw::RequestChannels<Pin> requestChannels{maxActors};
auto& requests = requestChannels.body();
auto& coatRequests = requestChannels.coat();
// One intrusive pin per physical Actor, shared by pending tasks/requests/natives.
// Native callbacks never remove entries: a task can finish before its callback
// returns, so use_count alone is safe only when THIS pool keeps the last pin.
// Deliberately process-lifetime storage: DLL/static teardown has no qualified
// engine thread. Normal releases happen ONLY through collectPins in SKSE tasks.
auto& pins = *new std::map<RE::Actor*, Pin>();
// A single VR player can retain scene objects. No State destruction, VM callback
// or static DLL teardown releases their last references; SKSE tasks own turnover.
struct VRBodyRetention {
    RE::FormID actor{};
    std::uint64_t runtime{}, world{};
    std::array<RE::NiPointer<RE::NiAVObject>, 2> graphs;
    std::array<RE::NiPointer<RE::NiAVObject>, claw::vrBipedPartCount> parts;
    std::array<RE::NiPointer<RE::BSGeometry>, claw::targetModelRoles.size()> worldRoles;
};
void releasePlayerRig();
auto& vrBodyRetention = *new VRBodyRetention();
std::uint64_t nextPinSerial{1}, nextRuntimeSerial{1};
std::recursive_mutex mutex;
std::uint64_t saveNamespace{};
std::uint64_t nextIdentity{1};
std::atomic<std::uint64_t> epoch{};
std::atomic<bool> enabled{}, scanPending{};
bool vrRuntime{}; // Fixed before callback/worker registration; no engine reads on the worker.
std::mutex initialWorldMutex;
claw::InitialWorldPolicy initialWorld;
claw::InitialWorldCheck initialWorldLastCheck{claw::InitialWorldCheck::disarmed};
const SKSE::TaskInterface* tasks{};
IBodyMorphInterface* morphs{};
IOverrideInterface* appearanceOverrides{};
std::optional<claw::appearance::CoatMatrix> coatMatrix;
RE::TESRace* beastRace{};
std::jthread timer;
#if defined(CLAW_PHYSICS_MODEL_HEADER)
const claw::physics::Model& compiledPhysicsModel(bool female, claw::PhysicsContactRoute route = claw::PhysicsContactRoute::stock) {
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
    if (route == claw::PhysicsContactRoute::equipped) return claw::physics::CompiledEquippedVRContactModel(female);
#else
    (void)route;
#endif
#if defined(CLAW_PHYSICS_RUNTIME_PROFILES)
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
    return claw::physics::CompiledVRPoseSupport(female);
}

struct PhysicsPoseSample {
    std::vector<claw::physics::PoseAffine> world, worldToBone;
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
    claw::physics::VRPoseOffer poseOffer;
    std::vector<claw::physics::Capsule> offeredCapsules;
#endif
#if defined(CLAW_TRACE_VR_POSE_ACK)
    std::optional<PhysicsPoseReceipt> poseReceipt;
#endif
};
std::map<RE::FormID, PhysicsBinding> physicsBindings;
bool physicsPopulationEnabled{};
bool obodySourcePopulationEnabled{};
std::uint32_t nextSourceBootstrapToken{1};
std::atomic<bool> obodyApiReady{};
std::atomic<bool> obodyApiAvailable{};
std::atomic<std::uint64_t> obodyProviderEpoch{};
std::atomic<std::uint64_t> obodyStockGenerationEpoch{std::numeric_limits<std::uint64_t>::max()};
std::atomic<bool> obodyActorListenerRegistered{};
#if defined(CLAW_OBODY_API_HEADER)
OBody::API::IPluginInterface* obodyAPI{};
class OBodyStockGeneration final : public OBody::API::IActorChangeEventListener {
public:
    using Generated = struct OBody::API::IActorChangeEventListener::OnActorGenerated;
    Generated::Response OnActorGenerated(::Actor*, Generated::Flags, Generated::Payload& payload) override {
        const auto providerEpoch = obodyProviderEpoch.load();
        if (obodyApiReady.load() && payload.responsiblePluginInterface == nullptr &&
            obodyStockGenerationEpoch.exchange(providerEpoch) != providerEpoch && tasks) {
            // The provider's internal CanDistribute path established the actual
            // save's distribution key. No actor or provider operation crosses here.
            tasks->AddTask([providerEpoch] {
                if (!enabled || !obodyApiReady || obodyProviderEpoch != providerEpoch ||
                    obodyStockGenerationEpoch != providerEpoch) return;
                if (auto* source = SKSE::GetModCallbackEventSource()) {
                    SKSE::ModCallbackEvent event;
                    event.eventName = "CLAWDistribution_OBodySourceAvailable";
                    event.strArg = "stock-generation-readiness"; event.numArg = 0; event.sender = nullptr;
                    source->SendEvent(&event);
                }
            });
        }
        return Generated::Response::None;
    }
} obodyStockGeneration;
class OBodyReadiness final : public OBody::API::IOBodyReadinessEventListener {
public:
    void OBodyIsReady() override {
        obodyApiAvailable = obodyAPI != nullptr;
        if (obodyAPI && !obodyActorListenerRegistered) obodyActorListenerRegistered = obodyAPI->RegisterEventListener(obodyStockGeneration);
        obodyApiReady.store(obodyAPI != nullptr);
    }
    void OBodyIsNoLongerReady() override {
        obodyApiReady.store(false); ++obodyProviderEpoch;
        obodyStockGenerationEpoch = std::numeric_limits<std::uint64_t>::max();
    }
} obodyReadiness;
#endif
bool sourceProviderReady() {
    return obodyApiReady.load() && obodyActorListenerRegistered.load() &&
        obodyStockGenerationEpoch.load() == obodyProviderEpoch.load();
}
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
std::jthread physicsWorker;
#endif
void observePhysics(RE::Actor* actor, bool retryPose = false);
void deferPhysicsTargetModel(RE::FormID id) {
    if (const auto it = physicsBindings.find(id); it != physicsBindings.end()) {
        auto& binding = it->second;
        binding.observation.deferModel(); binding.ready = false; binding.delivered = false;
        if (binding.condition.empty() || binding.condition == "waiting" || binding.condition == "human" || binding.condition == "unloaded")
            binding.condition = "waiting";
    }
}
void logError(State& state, std::string reason, Status status = Status::error);
void offerSourceBootstrap(RE::Actor* actor);
void revokeSourceBootstrap(State& state) {
    state.sourceRevoked = true; state.sourceReady = false;
    state.sourceValidationPending = false; state.sourceToken = 0;
}

Pin pinActor(RE::Actor* actor) {
    if (!actor) return {};
    if (const auto found = pins.find(actor); found != pins.end()) return found->second;
    if (pins.size() >= maxActors || nextPinSerial == std::numeric_limits<std::uint64_t>::max()) return {};
    auto pin = std::make_shared<ActorPin>(actor, nextPinSerial++);
    pins.emplace(actor, pin);
    return pin;
}

// Called only in SKSE tasks. State owns no intrusive Actor pin. The pool protects
// pending/native owners until their final main-safe collection.
void collectPins() {
    claw::collectUnshared(pins);
    if (vrBodyRetention.runtime) {
        const auto state = states.find(vrBodyRetention.actor);
        const bool owned = enabled && vrBodyRetention.world == epoch && state != states.end() &&
            !state->second.quarantined && state->second.runtimeSerial == vrBodyRetention.runtime && state->second.vrBody;
        if (!owned) { releasePlayerRig(); vrBodyRetention = {}; } // Main-task-only release of stale graph/clone identities.
    }
    for (auto it = physicsRoots.begin(); it != physicsRoots.end();) {
        const auto binding = physicsBindings.find(it->first);
        const auto state = states.find(it->first);
        const bool sameState = state != states.end() && !state->second.quarantined &&
            state->second.runtimeSerial == it->second.owner.runtime && state->second.runtimePointer == it->second.actor;
        const bool physical = it->second.owner.world == epoch && sameState &&
            ((binding != physicsBindings.end() && binding->second.pointer == it->second.actor) ||
             physicsRegistrationRequests.contains(it->second.actor));
        if (physical) { ++it; continue; }
        if (state != states.end() && state->second.physicsAuthority.matches(it->second.owner)) {
            state->second.physicsAuthority.suspend(); state->second.physicsAuthority.forgetStamp();
        }
        it = physicsRoots.erase(it); // Main-task-only root/part retirement; cheap rejection history remains in State.
    }
}
// SKSE VR holds its queue lock while running tasks. Call without the state mutex.
void queuePinCollection() {
    if (tasks) tasks->AddTask([] { std::lock_guard lock(mutex); collectPins(); });
}

bool currentOwner(RE::Actor* actor) {
    return actor && !actor->IsDeleted() && RE::TESForm::LookupByID<RE::Actor>(actor->GetFormID()) == actor;
}
bool boundTo(const State& state, const RE::Actor* actor) {
    return state.runtimeSerial && state.runtimePointer == actor;
}
void quarantine(State& state, std::string error) {
    for (const auto& [id, candidate] : states) if (&candidate == &state) { claw::appearance::runtime.forget(id); break; }
    revokeSourceBootstrap(state);
    state.quarantined = true; state.runtimeSerial = 0; state.runtimePointer = nullptr;
    state.runtimeHandle.reset(); state.cache.clear();
    state.physicsAuthority.reject(claw::PhysicsRejection::identity);
    state.vrBody.reset();
    logError(state, std::move(error));
}
void quarantineOnTask(State& state, std::string error) {
    quarantine(state, std::move(error));
    collectPins();
}
void checkRuntimeInstances() {
    for (auto it = states.begin(); it != states.end();) {
        auto& state = it->second;
        if (!state.runtimeSerial || state.quarantined) { ++it; continue; }
        const auto actor = std::as_const(state.runtimeHandle).get(); // Const resolution; strong temporary lives only in this main task.
        if (!claw::sameRuntimeActor(state.runtimePointer, actor.get(), state.runtimePointer)) {
            quarantineOnTask(state, "runtime actor handle expired or changed; saved assignment quarantined");
        } else if (actor->IsDeleted()) {
            if (const auto pin = pins.find(actor.get()); pin != pins.end()) requestChannels.eraseOwner(it->first, pin->second->serial);
            requestChannels.eraseOwner(it->first, state.latestRequest.token.owner);
            requestChannels.eraseOwner(it->first, state.latestCoatRequest.token.owner);
            claw::appearance::runtime.forget(it->first);
            it = states.erase(it);
            continue;
        } else if (RE::TESForm::LookupByID<RE::Actor>(it->first) != actor.get()) {
            quarantineOnTask(state, "runtime actor no longer owns saved FormID; assignment quarantined");
        } else if (!actor->Is3DLoaded() || !actor->Get3D()) {
            claw::appearance::runtime.restore(actor.get());
            state.status = Status::unloaded; state.dirty = true;
            if (state.defaultRoot) revokeSourceBootstrap(state);
        }
        ++it;
    }
}
const claw::RequestLedger<Pin>::Request* actorRequest(RE::Actor* actor) {
    if (!actor) return nullptr;
    const auto pin = pins.find(actor);
    const auto found = states.find(actor->formID);
    const State* state = found != states.end() && boundTo(found->second, actor) && !found->second.quarantined ? &found->second : nullptr;
    return claw::resolveActorRequest(requests, actor->formID, epoch.load(), pin == pins.end() ? 0 : pin->second->serial,
        state ? &state->latestRequest : nullptr, state ? state->runtimeSerial : 0);
}

bool pendingActorRequest(RE::Actor* actor) {
    const auto* request = actorRequest(actor);
    return request && request->error.empty();
}
const claw::RequestLedger<Pin>::Request* coatActorRequest(RE::Actor* actor) {
    if (!actor) return nullptr;
    const auto pin = pins.find(actor);
    const auto found = states.find(actor->formID);
    const State* state = found != states.end() && boundTo(found->second, actor) && !found->second.quarantined ? &found->second : nullptr;
    return claw::resolveActorRequest(coatRequests, actor->formID, epoch.load(), pin == pins.end() ? 0 : pin->second->serial,
        state ? &state->latestCoatRequest : nullptr, state ? state->runtimeSerial : 0);
}

bool sourcePolicyAllows(const State& state, RE::Actor* actor) {
    return claw::SourceBootstrapPolicy{state.adoptedDefault, state.firstSeenBeast, state.observedHuman,
        state.humanWeight >= 0, state.sourceRevoked, state.suppressed, state.quarantined,
        state.sourceClaimed, pendingActorRequest(actor), state.link.hasProviderSources()}.allows();
}

void logError(State& state, std::string reason, Status status) {
    if (state.error != reason) SKSE::log::warn("CLAW Distribution: {}", reason);
    state.error = std::move(reason);
    state.status = status;
}

std::uint64_t newNamespace() {
    std::random_device random;
    const auto value = (static_cast<std::uint64_t>(random()) << 32) | random();
    return value ? value : 1;
}

const std::array<std::uint64_t, 2> physicsProcessNonce{newNamespace(), newNamespace()};
std::uint64_t physicsSessionRevision{1}, physicsSessionWorld{};
bool physicsSessionAuthorized{};
std::string physicsSessionToken() {
    if (!enabled || !physicsSessionRevision || !physicsSessionWorld || physicsSessionWorld != epoch) return {};
    return "CLAW.Physics.2/" + std::to_string(physicsProcessNonce[0]) + "/" +
        std::to_string(physicsProcessNonce[1]) + "/" + std::to_string(physicsSessionWorld) + "/" + std::to_string(physicsSessionRevision);
}
bool physicsSessionMatches(std::string_view expected) { return !expected.empty() && expected == physicsSessionToken(); }
claw::PhysicsOwner physicsOwner(const State& state) { return {epoch.load(), state.runtimeSerial}; }

::TESObjectREFR* skeeReference(RE::Actor* actor);
void captureSources(RE::Actor* actor, claw::MorphLink& link, claw::Sex boundSex, claw::HumanTraits& humanTraits);
claw::BodyFamilySelection automaticFamily(RE::Actor* actor, claw::Sex sex) {
    const auto fallback = claw::BodyFamilySelection{morphProfiles.defaultFor(sex)};
    if (bodyFamilyBindings.empty()) return fallback;
    if (!beastRace) if (auto* data = RE::TESDataHandler::GetSingleton())
        beastRace = data->LookupForm<RE::TESRace>(0xCDD84, "Skyrim.esm");
    auto* race = actor->GetRace();
    // A wolf mesh cannot identify its former body. Existing saved/manual links
    // bypass new adoption, and originally-beast actors retain the sex default.
    if (!claw::humanSourceEligible(beastRace ? beastRace->GetFormID() : 0,
        race ? race->GetFormID() : 0, race && race->HasKeywordString("ActorTypeNPC")))
        return bodyFamilyBindings.select(sex, {}, morphProfiles, false);
    std::vector<std::string> models;
    // The parameterless GetSkin reads NPC skin then race skin. The slot overload
    // prefers worn armour and must not be used for identifying the source body.
    if (const auto* skin = actor->GetSkin()) for (auto* addon : skin->armorAddons) {
        if (!addon || !addon->HasPartOf(RE::BGSBipedObjectForm::BipedObjectSlot::kBody) || !addon->IsValidRace(race)) continue;
        if (const auto* path = addon->bipedModels[static_cast<std::size_t>(sex)].GetModel(); path && *path) models.emplace_back(path);
    }
    return bodyFamilyBindings.select(sex, models, morphProfiles);
}
State* stateFor(RE::Actor* actor, bool create, bool adoptDefaults = true) {
    if (!currentOwner(actor) || !actor->GetActorBase()) return nullptr;
    const auto id = actor->GetFormID();
    auto found = states.find(id);
    RE::VMHandle handle{};
    if (auto* vm = RE::BSScript::Internal::VirtualMachine::GetSingleton()) {
        if (auto* policy = vm->GetObjectHandlePolicy()) {
            handle = policy->GetHandleForObject(actor->GetFormType(), actor);
            if (handle == policy->EmptyHandle()) handle = 0;
        }
    }
    if (found != states.end()) {
        auto& state = found->second;
        if (state.quarantined) return &state;
        if (!claw::mayBindRestoredIdentity(state.vmHandle, handle, false)) {
            quarantineOnTask(state, "actor VM deletion identity unavailable or changed; assignment quarantined");
            return &state;
        }
        if (state.runtimeSerial) {
            const auto witness = std::as_const(state.runtimeHandle).get();
            if (!claw::sameRuntimeActor(state.runtimePointer, witness.get(), actor))
                quarantineOnTask(state, "actor runtime identity conflicts with saved FormID; assignment quarantined");
            return &state;
        }
        if (nextRuntimeSerial == std::numeric_limits<std::uint64_t>::max()) return nullptr;
        const auto runtime = actor->GetHandle();
        const auto witness = runtime.get();
        if (!witness || witness.get() != actor) {
            quarantineOnTask(state, "restored runtime actor handle unavailable; assignment quarantined");
            return &state;
        }
        state.runtimeHandle = runtime; state.runtimePointer = actor; state.runtimeSerial = nextRuntimeSerial++;
        state.physicsAuthority = claw::PhysicsAuthority{{epoch.load(), state.runtimeSerial}};
        return &state;
    }
    if (!create || !handle || states.size() >= maxActors || nextIdentity == std::numeric_limits<std::uint64_t>::max() ||
        nextRuntimeSerial == std::numeric_limits<std::uint64_t>::max()) return nullptr;
    const auto runtime = actor->GetHandle();
    const auto witness = runtime.get();
    if (!witness || witness.get() != actor) return nullptr;
    if (!saveNamespace) saveNamespace = newNamespace();
    State state;
    const auto newSex = actor->GetActorBase()->GetSex();
    if (newSex != RE::SEX::kMale && newSex != RE::SEX::kFemale) return nullptr;
    state.sex = newSex == RE::SEX::kFemale ? claw::Sex::female : claw::Sex::male;
    const auto family = adoptDefaults ? automaticFamily(actor, state.sex) : claw::BodyFamilySelection{};
    if (family.blocked()) {
        if (bodyBindingWarnings.size() < maxActors && bodyBindingWarnings.emplace(id).second)
            SKSE::log::warn("CLAW actor {:08X}: ambiguous or invalid skin family binding; automatic adoption withheld", id);
        return nullptr;
    }
    if (const auto* profile = family.profile) {
        if (!morphs) return nullptr; // No empty identity is minted before a full source capture.
        auto link = profile->link;
        try { captureSources(actor, link, state.sex, state.humanTraits); }
        catch (const std::exception& error) { SKSE::log::warn("CLAW default family source capture: {}", error.what()); return nullptr; }
        state.link = std::move(link);
        state.adoptedDefault = true;
        if (!beastRace) if (auto* data = RE::TESDataHandler::GetSingleton())
            beastRace = data->LookupForm<RE::TESRace>(0xCDD84, "Skyrim.esm");
        state.firstSeenBeast = beastRace && actor->GetRace() == beastRace;
        state.defaultRoot = reinterpret_cast<std::uintptr_t>(actor->Get3D());
        for (const auto& [name, value] : state.link.sourceValues) {
            if (claw::morphSourceKind(name) != 0) continue;
            (void)value;
            if (value != 0 || morphs->HasBodyMorphName(skeeReference(actor), name.c_str())) { revokeSourceBootstrap(state); break; }
        }
    }
    state.identity = nextIdentity++;
    state.vmHandle = handle;
    state.runtimeHandle = runtime; state.runtimePointer = actor; state.runtimeSerial = nextRuntimeSerial++;
    state.physicsAuthority = claw::PhysicsAuthority{{epoch.load(), state.runtimeSerial}};
    return &states.emplace(id, std::move(state)).first->second;
}

::TESObjectREFR* skeeReference(RE::Actor* actor) {
    // SKEE's ABI takes the actual reference object, never a Papyrus handle or an
    // Actor sub-interface. First perform the SDK's typed base conversion; only
    // the official header's opaque global namespace spelling needs bridging.
    auto* reference = static_cast<RE::TESObjectREFR*>(actor);
    return reinterpret_cast<::TESObjectREFR*>(reference);
}

void physicsEvent(RE::Actor* actor, std::string_view kind, std::uint32_t sequence = 0) {
    if (auto* source = SKSE::GetModCallbackEventSource()) {
        SKSE::ModCallbackEvent event;
        event.eventName = "CLAWPhysics_Observation"; event.strArg = kind.data();
        event.numArg = static_cast<float>(sequence); event.sender = actor;
        source->SendEvent(&event);
    }
}

void sourceBootstrapEvent(RE::Actor* actor, State& state, bool ready) {
    if (auto* source = SKSE::GetModCallbackEventSource()) {
        SKSE::ModCallbackEvent event;
        event.eventName = ready ? "CLAWDistribution_OBodySourceReady" : "CLAWDistribution_OBodySourceCandidate";
        event.strArg = state.sourceProfile;
        event.numArg = static_cast<float>(state.sourceToken); event.sender = actor;
        source->SendEvent(&event);
    }
}

bool sourceBootstrapLive(RE::Actor* actor, State& state) {
    if (!enabled || !obodySourcePopulationEnabled || !morphs || !sourceProviderReady() ||
        !sourcePolicyAllows(state, actor) ||
        !currentOwner(actor) || !boundTo(state, actor) || state.quarantined || state.suppressed ||
        !state.adoptedDefault || !state.firstSeenBeast || state.observedHuman || state.humanWeight >= 0 ||
        state.sourceRevoked || state.sourceClaimed || !state.link.enabled() || !state.link.captured ||
        state.beastWeight < 0 || state.status != Status::applied || actor->GetRace() != beastRace ||
        !actor->Is3DLoaded() || !actor->Get3D()) return false;
    const auto witness = std::as_const(state.runtimeHandle).get();
    const auto* base = actor->GetActorBase();
    const auto* declared = morphProfiles.defaultFor(state.sex);
    const auto root = reinterpret_cast<std::uintptr_t>(actor->Get3D());
    const float rawWeight = base ? base->weight : std::numeric_limits<float>::quiet_NaN();
    if (!witness || witness.get() != actor || !base || !std::isfinite(rawWeight) || rawWeight < 0 || rawWeight > 100 ||
        (base->GetSex() != RE::SEX::kMale && base->GetSex() != RE::SEX::kFemale) ||
        (base->GetSex() == RE::SEX::kFemale) != (state.sex == claw::Sex::female) ||
        !declared || declared->id != state.link.profile || state.lastRoot != root ||
        (state.defaultRoot && state.defaultRoot != root) || state.link.sourceValues.empty()) return false;
    for (const auto& [name, value] : state.link.sourceValues) {
        if (claw::morphSourceKind(name) != 0) continue;
        (void)value;
        // Name presence protects zero-valued keys too; a sum of zero is not unassigned.
        if (value != 0 || morphs->HasBodyMorphName(skeeReference(actor), name.c_str())) { revokeSourceBootstrap(state); return false; }
    }
    try { captureSources(actor, state.link, state.sex, state.humanTraits); }
    catch (const std::exception&) { return false; }
    for (const auto& [name, value] : state.link.sourceValues) {
        if (claw::morphSourceKind(name) != 0) continue;
        if (value != 0 || morphs->HasBodyMorphName(skeeReference(actor), name.c_str())) { revokeSourceBootstrap(state); return false; }
    }
    return true;
}

void offerSourceBootstrap(RE::Actor* actor) {
    if (!actor) return;
    const auto found = states.find(actor->GetFormID());
    if (found == states.end() || !boundTo(found->second, actor)) return;
    auto& state = found->second;
    if (pendingActorRequest(actor)) return; // Includes accepted intent before State creation.
    if (!state.adoptedDefault || state.sourceRevoked || state.sourceClaimed) return;
    const auto root = reinterpret_cast<std::uintptr_t>(actor->Get3D());
    if (state.observedHuman || (state.defaultRoot && state.defaultRoot != root)) { revokeSourceBootstrap(state); return; }
    if (state.sourceAdvertised && state.sourceProviderEpoch != obodyProviderEpoch) { revokeSourceBootstrap(state); return; }
    if (!state.defaultRoot && root) state.defaultRoot = root;
    if (!obodySourcePopulationEnabled) return;
    if (!sourceBootstrapLive(actor, state)) {
        if (state.sourceAdvertised) revokeSourceBootstrap(state);
        return;
    }
    if (state.sourceAdvertised) return; // No event retry loop, even without a consumer.
    if (nextSourceBootstrapToken >= 0x01000000U) { revokeSourceBootstrap(state); return; }
    state.sourceAdvertised = true; state.sourceToken = nextSourceBootstrapToken++;
    state.sourceWorld = epoch.load(); state.sourceRuntime = state.runtimeSerial;
    state.sourceProviderEpoch = obodyProviderEpoch.load();
    state.sourceRoot = root; state.sourceSex = state.sex; state.sourceProfile = state.link.profile;
    sourceBootstrapEvent(actor, state, false);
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
    const auto state = states.find(actor->GetFormID());
    if (state != states.end() && boundTo(state->second, binding.pointer) && state->second.runtimeSerial == binding.runtime) {
        if (reason == claw::PhysicsRejection::model) state->second.physicsAuthority.requireModel(false);
        else state->second.physicsAuthority.reject(reason);
        binding.condition = state->second.physicsAuthority.condition();
    } else binding.condition = "identity";
    binding.ready = false; binding.delivered = false; binding.observation.invalidate();
    physicsPopulationBlocked.insert_or_assign(actor->GetFormID(), binding.runtime);
    physicsEvent(actor, binding.condition);
}

struct TargetModelSample {
    RE::NiPointer<RE::NiAVObject> root;
    std::array<RE::NiPointer<RE::BSGeometry>, claw::targetModelRoles.size()> roles;
    claw::TargetModelObservation observation;
};

TargetModelSample sampleTargetModel(RE::Actor* actor) {
    // Main-task only. Required geometries stay pinned through application and
    // the final comparison, including replacement beneath an unchanged root.
    TargetModelSample sample;
    sample.root.reset(actor->Is3DLoaded() ? actor->Get3D(false) : nullptr);
    std::array<RE::BSFixedString, claw::targetModelRoles.size()> names;
    for (std::size_t i = 0; i < names.size(); ++i) names[i] = RE::BSFixedString{claw::targetModelRoles[i].data()};
    sample.observation = claw::collectTargetModel(sample.root.get(), [&](RE::NiAVObject* object) {
        auto* geometry = object->AsGeometry();
        claw::TargetModelObject actual{geometry != nullptr};
        for (std::size_t i = 0; i < names.size(); ++i) if (object->name == names[i]) {
            actual.role = i;
            if (geometry && !sample.roles[i]) sample.roles[i].reset(geometry);
            break;
        }
        return actual;
    }, [](RE::NiAVObject* object, auto&& push) {
        if (auto* node = object->AsNode()) for (const auto& child : node->GetChildren())
            if (!push(child.get())) return false;
        return true;
    });
    return sample;
}

bool reciprocalPoseRoute(const RE::NiAVObject* node, const RE::NiAVObject* root) {
    for (unsigned depth = 0; node && depth < 48; ++depth) {
        if (node == root) return true;
        const auto* parent = node->parent;
        if (!parent || std::ranges::none_of(parent->GetChildren(), [node](const auto& child) {
            return child.get() == node;
        })) return false;
        node = parent;
    }
    return false;
}

std::string_view boundedPhysicsAliasText(const char* text) {
    constexpr std::size_t limit = 260;
    const auto length = text ? strnlen_s(text, limit) : 0;
    return length && length < limit ? std::string_view{text, length} : std::string_view{};
}

std::string_view physicsAliasBodyTri(const RE::BSGeometry* geometry) {
    const auto* extra = geometry ? netimmerse_cast<RE::NiStringExtraData*>(geometry->GetExtraData("BODYTRI")) : nullptr;
    return extra ? boundedPhysicsAliasText(extra->value) : std::string_view{};
}

bool isPhysicsAliasPath(std::string_view value) {
    constexpr std::string_view prefix = R"(Actors\WerewolfBeast\CLAW\FirstPerson\)";
    return value.size() > prefix.size() && claw::samePhysicsAssetPath(value.substr(0, prefix.size()), prefix);
}

bool emptyPhysicsBodySlot(const RE::BIPOBJECT& slot) {
    const auto* path = slot.part ? slot.part->GetModel() : nullptr;
    return !slot.item && !slot.addon && !slot.partClone && !slot.partHandle && (!path || !*path);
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
    std::uint32_t triangles{};
    for (std::size_t i = 0; i < partition->numPartitions; ++i) {
        const auto& row = partition->partitions[i];
        if (row.strips || !row.triangles || !row.triList) return std::nullopt;
        triangles += row.triangles;
    }
    if ((extent.vertexCount && extent.vertexCount != partition->vertexCount) ||
        (extent.triangleCount && extent.triangleCount != triangles)) return std::nullopt;
    return std::pair{partition->vertexCount, triangles};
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

std::optional<bool> physicsAliasVisible(const RE::NiAVObject& shape, const RE::NiAVObject& root) {
    const auto* object = &shape;
    bool visible = true;
    for (unsigned depth = 0; object && depth < 48; ++depth, object = object->parent) {
        visible = visible && !object->GetAppCulled();
        if (object == &root) return visible;
    }
    return std::nullopt;
}

const claw::PhysicsAliasAssetReadback& physicsAliasAssets(bool female) {
    // Read through the game's effective loose Data files under MO2. Cache the
    // outcome for the process, including a mismatch. Asset changes require a restart.
    static std::array<std::optional<claw::PhysicsAliasAssetReadback>, 2> known;
    auto& readback = known[female ? 1 : 0];
    if (!readback) {
        try { readback = claw::validateLoosePhysicsAliasAssets("Data", female); }
        catch (const std::filesystem::filesystem_error&) { readback.emplace(claw::PhysicsAliasAssetReadback{{}, "Data path"}); }
    }
    return *readback;
}

std::optional<claw::PhysicsAliasAdmission> observeVRPlayerAlias(RE::Actor& actor, const TargetModelSample& target, bool female) {
    if (!vrRuntime || &actor != RE::PlayerCharacter::GetSingleton()) return std::nullopt;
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
                    linked && target.root ? physicsAliasVisible(*geometry, *target.root) : std::nullopt};
            }
            return claw::TargetModelObject{true};
        }, [](RE::NiAVObject* object, auto&& push) {
            if (const auto* node = object->AsNode()) for (const auto& child : node->GetChildren()) {
                if (!push(child.get())) return false;
            }
            return true;
        });
    const bool attached = handle && base && (base->GetSex() == (female ? RE::SEX::kFemale : RE::SEX::kMale)) &&
        target.root && actor.Is3DLoaded() && actor.Get3D(false) == target.root.get() &&
        actor.loadedData && actor.loadedData->data3D == target.root && actor.GetHandle() == handle &&
        world->actorRef.get().get() == &actor && world->root &&
        reciprocalPoseRoute(clone.get(), target.root.get()) && reciprocalPoseRoute(clone.get(), world->root);
    const bool separate = first && firstRoot && first.get() != world.get() && firstRoot.get() != target.root.get();
    const bool alternateEmpty = separate && emptyPhysicsBodySlot(first->objects[slot]) &&
        emptyPhysicsBodySlot(first->bufferedObjects[slot]);
    const bool bufferEmpty = emptyPhysicsBodySlot(world->bufferedObjects[slot]);
    const bool complete = walk.collection == claw::TargetModelCollection::complete && walk.geometries == used;
    claw::PhysicsAliasObservation evidence{actor.GetFormID(), base ? base->GetFormID() : 0U, race ? race->GetFormID() : 0U,
        vrRuntime, complete, attached, separate, alternateEmpty, std::span(shapes).first(used), {}};
    if (complete && attached && alternateEmpty && bufferEmpty) {
        const auto& assets = physicsAliasAssets(female);
        if (!assets.failure.empty()) SKSE::log::warn("CLAW VR player alias Data pin failed at {}", assets.failure);
        evidence.assets = assets.verified;
    }
    if (actor.Get3D(false) != target.root.get() || actor.GetBiped(false).get() != world.get() ||
        actor.Get3D(true) != firstRoot.get() || actor.GetBiped(true).get() != first.get() ||
        active.partClone != clone || actor.GetActorBase() != base || actor.GetRace() != race || actor.GetHandle() != handle)
        return claw::PhysicsAliasAdmission::actorOrRouteMismatch;
    // The independently validated alias route is not yet published to the
    // provider. An empty evaluator identity keeps legacy fitted numbers out.
    return claw::selectContactRoute(forms, std::nullopt, true, bufferEmpty, modelPath, female, &evidence).aliasAdmission;
}

std::string_view physicsAliasDiagnostic(claw::PhysicsAliasAdmission admission) {
    switch (admission) {
    case claw::PhysicsAliasAdmission::unobserved: return "no alias evidence";
    case claw::PhysicsAliasAdmission::actorOrRouteMismatch: return "owned active Body32 or view evidence did not match";
    case claw::PhysicsAliasAdmission::assetMismatch: return "effective Data files did not match";
    case claw::PhysicsAliasAdmission::shapeMismatch: return "active shape roster, visibility, extent or BODYTRI did not match";
    case claw::PhysicsAliasAdmission::evaluatorUnavailable: return "exact alias candidate; alias evaluator and host unavailable";
    case claw::PhysicsAliasAdmission::evaluatorMismatch: return "alias evaluator identity did not match";
    case claw::PhysicsAliasAdmission::admitted: return "alias evaluator admitted; host unsupported";
    }
    return "unavailable";
}

bool requirePhysicsTargetModel(RE::Actor* actor, PhysicsBinding& binding) {
    const auto actual = sampleTargetModel(actor);
    if (const auto alias = observeVRPlayerAlias(*actor, actual, binding.female)) {
        SKSE::log::warn("CLAW VR player alias contact {:08X}: {}", actor->GetFormID(), physicsAliasDiagnostic(*alias));
        // Reuse the existing terminal model rejection and scoped host cleanup.
        rejectPhysics(actor, binding, claw::PhysicsRejection::model);
        return false;
    }
    const auto availability = claw::targetModelAvailability(actual.observation);
    if (availability == claw::TargetModelAvailability::ready) return true;
    if (availability == claw::TargetModelAvailability::missing || availability == claw::TargetModelAvailability::ambiguous)
        rejectPhysics(actor, binding, claw::PhysicsRejection::model);
    else deferPhysicsTargetModel(actor->GetFormID());
    return false;
}

// Called only on existing main-task paths, and only for one of the sixteen
// physical registrations/pending requests/cleanup contexts. Virgin State is cheap.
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
        reinterpret_cast<std::uintptr_t>(current.get()), sex, beastRace && actor->GetRace() == beastRace, loaded};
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
    state.physicsAuthority.observe(stamp); // Old root and every part remain retained through comparison.
    auto& lease = physicsRoots[actor->GetFormID()];
    lease.owner = physicsOwner(state); lease.actor = actor;
    lease.root = std::move(current); lease.parts = std::move(currentParts); // Main-task-only turnover.
    return true;
}

void signalPhysicsSnapshot(RE::Actor* actor, const PhysicsBinding& binding) {
    physicsEvent(actor, binding.poseBaseSnapshot ? "pose" : "snapshot", binding.snapshot);
}

void publishPhysics(RE::Actor* actor, PhysicsBinding& binding, std::uint32_t poseBaseSnapshot = 0,
        std::vector<std::int32_t> poseChangedSlots = {}, PhysicsFitWork* job = nullptr) {
    const auto state = states.find(actor->GetFormID());
    if (state == states.end() || !state->second.physicsAuthority.publishable(physicsOwner(state->second), binding.authorityRevision)) return;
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

void invalidatePhysics(RE::FormID id) {
    const auto it = physicsBindings.find(id);
    if (it == physicsBindings.end()) return;
    auto& binding = it->second;
    binding.observation.invalidate();
    binding.ready = false;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (binding.poseOffer.captured) discardPhysicsPoseOffer(binding, false);
#endif
}

RE::NiAVObject* physicsActorRoot(RE::Actor* actor) {
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (vrRuntime) return actor->Get3D(false);
#endif
    return actor->Get3D();
}

#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
struct PhysicsPoseGraphRejection {
    std::string_view boundary, subject;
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
    }, [](RE::NiAVObject* object, auto&& push) {
        if (const auto* node = object->AsNode()) for (const auto& child : node->GetChildren())
            if (!push(child.get())) return false;
        return true;
    });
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
        return true;
    };
    for (const auto& route : support.shapes)
        if (!readShape(route, true)) return std::nullopt;
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
    if (result.route == claw::PhysicsContactRoute::equipped)
        for (const auto& route : claw::physics::CompiledEquippedVRContactShapes(female))
            if (!readShape(route, false)) return std::nullopt;
#endif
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
    return result;
}

PhysicsPoseSample samplePhysicsPose(const PhysicsPoseGraph& graph, const RE::NiPoint3& origin) {
    PhysicsPoseSample result;
    result.captured = std::chrono::steady_clock::now();
    result.world.reserve(graph.bones.size());
    result.worldToBone.reserve(graph.bones.size());
    for (const auto& bone : graph.bones) {
        const auto world = bone->world;
        if (!std::isfinite(world.scale) || world.scale <= 0) throw std::invalid_argument("Invalid pose scale");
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

std::vector<claw::physics::Capsule> fitPhysicsPose(const PhysicsFitWork& job, const claw::physics::Model& compiled,
        std::span<const double> values) {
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
}
#endif

#if defined(CLAW_PHYSICS_MODEL_HEADER)
void startPhysicsWorker() {
    physicsWorker = std::jthread([](std::stop_token stop) {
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
                if (!job.poseBaseSnapshot) capsules = claw::physics::Evaluate(compiled, values, job.weight);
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
            tasks->AddTask([job = std::move(job), capsules = std::move(capsules), error = std::move(error)]() mutable {
                std::lock_guard lock(mutex);
                const auto found = physicsBindings.find(job.id);
                if (found == physicsBindings.end() || found->second.registration != job.registration) return;
                auto& binding = found->second; binding.fitPending = false;
                if (!enabled || job.world != epoch || binding.world != job.world || !binding.active ||
                    binding.generation != job.generation || !binding.condition.empty() ||
                    binding.observation.root != job.root || binding.observation.sequence != job.observationSequence ||
                    binding.observation.dirty || binding.observation.stablePasses < 2 || binding.observation.published != job.values ||
                    binding.observation.publishedWeight != job.weight) return;
                if (job.poseBaseSnapshot && (!binding.ready || !binding.delivered || binding.needsFit ||
                    binding.snapshot != job.poseBaseSnapshot)) return;
                const auto witness = std::as_const(binding.actor).get();
                auto* actor = witness.get();
                const auto state = states.find(job.id);
                if (!actor || actor != binding.pointer || !currentOwner(actor) || state == states.end() ||
                    state->second.quarantined || !boundTo(state->second, actor) || state->second.runtimeSerial != binding.runtime ||
                    !state->second.physicsAuthority.publishable(physicsOwner(state->second), binding.authorityRevision)) return;
                if (!observePhysicsContext(actor, state->second)) { rejectPhysics(actor, binding, claw::PhysicsRejection::identity); return; }
                if (!state->second.physicsAuthority.publishable(physicsOwner(state->second), binding.authorityRevision) ||
                    !actor->Is3DLoaded() || reinterpret_cast<std::uintptr_t>(physicsActorRoot(actor)) != job.root || actor->GetRace() != beastRace) return;
                if (!requirePhysicsTargetModel(actor, binding)) return;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
                if (job.pose) {
                    const auto geometry = samplePhysicsPoseGraph(actor, job.female);
                    if (binding.poseRoute != job.route || !geometry || geometry->route != job.route ||
                        *geometry != physicsRoots.at(job.id).poseGraph) {
                        rejectPhysics(actor, binding, claw::PhysicsRejection::model); return;
                    }
                }
#endif
                if (!morphs) { rejectPhysics(actor, binding, claw::PhysicsRejection::provider); return; }
                const auto* base = actor->GetActorBase();
                const float rawWeight = base ? base->weight : std::numeric_limits<float>::quiet_NaN();
                if (!base) { rejectPhysics(actor, binding, claw::PhysicsRejection::identity); return; }
                if (!std::isfinite(rawWeight) || rawWeight < 0 || rawWeight > 100) {
                    rejectPhysics(actor, binding, claw::PhysicsRejection::weight); return;
                }
                if (rawWeight / 100.0F != job.weight) return;
                const auto actualSex = base->GetSex();
                if ((actualSex != RE::SEX::kMale && actualSex != RE::SEX::kFemale) ||
                    (actualSex == RE::SEX::kFemale) != binding.female) {
                    rejectPhysics(actor, binding, claw::PhysicsRejection::identity); return;
                }
                // A writer can change a foreign key while the pure fit runs.
                // Re-read the exact provider aggregate before publishing it.
                for (std::size_t index = 0; index < binding.names.size(); ++index)
                    if (morphs->GetBodyMorphs(skeeReference(actor), binding.names[index].c_str()) != job.values[index]) {
                        binding.observation.invalidate(); binding.ready = false; return;
                    }
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
                // Full TRI/weight refits use pose data too. Keep the requested
                // refit pending until a fresh result is ready on this task.
                if (vrRuntime && (!job.pose ||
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
}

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
    if (vrRuntime) {
        const auto lease = physicsRoots.find(id);
        if (lease == physicsRoots.end() || !lease->second.root || lease->second.root.get() != physicsActorRoot(actor)) return;
        PhysicsPoseGraphRejection refusal;
        graph = samplePhysicsPoseGraph(actor, binding.female, &refusal);
        if (!graph || (binding.poseRoute && *binding.poseRoute != graph->route)) {
            if (graph) refusal = {"active pose route changed", {}};
            SKSE::log::warn("CLAW posed VR model does not match the admitted skin and provider attachment route for {:08X}: {} {}",
                id, refusal.boundary, refusal.subject);
            rejectPhysics(actor, binding, claw::PhysicsRejection::model);
            return;
        }
        binding.poseRoute = job.route = graph->route;
        try { job.pose = samplePhysicsPose(*graph, lease->second.root->world.translate); }
        catch (const std::invalid_argument&) { return; } // A later observation may have a complete pose.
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

void observePhysics(RE::Actor* actor, bool retryPose) {
    if (!actor) return;
    const auto found = physicsBindings.find(actor->GetFormID());
    if (found == physicsBindings.end()) return;
    auto& binding = found->second;
    if (!binding.active) return;
    const auto state = states.find(actor->GetFormID());
    const auto witness = std::as_const(binding.actor).get();
    const auto* observedBase = actor->GetActorBase();
    const float rawWeight = observedBase ? observedBase->weight : std::numeric_limits<float>::quiet_NaN();
    if (binding.pointer != actor) {
        if (state != states.end() && state->second.runtimeSerial == binding.runtime &&
            state->second.physicsAuthority.matches({binding.world, binding.runtime}))
            state->second.physicsAuthority.reject(claw::PhysicsRejection::identity);
        binding.ready = false; binding.observation.invalidate(); binding.condition = "identity";
        if (witness && witness.get() == binding.pointer) physicsEvent(witness.get(), "identity");
        return;
    }
    auto condition = [&]() -> std::string {
        if (!enabled || binding.world != epoch || !currentOwner(actor) || !witness || witness.get() != actor ||
            binding.pointer != actor || state == states.end() || state->second.quarantined ||
            !boundTo(state->second, actor) || state->second.runtimeSerial != binding.runtime) return "identity";
        if (!morphs) return "provider";
        const auto* base = observedBase;
        if (!base) return "identity";
        if (!std::isfinite(rawWeight) || rawWeight < 0 || rawWeight > 100) return "weight";
        const auto sex = base->GetSex();
        if ((sex != RE::SEX::kMale && sex != RE::SEX::kFemale) || (sex == RE::SEX::kFemale) != binding.female) return "identity";
        return {};
    }();
    if (!condition.empty()) { rejectPhysics(actor, binding, physicsRejection(condition)); return; }
    if (!observePhysicsContext(actor, state->second)) {
        rejectPhysics(actor, binding, claw::PhysicsRejection::identity); return;
    }
    auto& authority = state->second.physicsAuthority;
    if (authority.rejected()) {
        binding.ready = false; binding.observation.invalidate(); binding.observation.root = 0;
        const std::string terminal{authority.condition()};
        if (binding.condition != terminal) binding.delivered = false;
        binding.condition = terminal;
        physicsPopulationBlocked.insert_or_assign(actor->GetFormID(), binding.runtime);
        if (!binding.delivered) physicsEvent(actor, binding.condition);
        return;
    }
    if (!authority.renewable(physicsOwner(state->second))) { binding.ready = false; return; }
    if (!beastRace || actor->GetRace() != beastRace) condition = "human";
    else if (!actor->Is3DLoaded() || !physicsActorRoot(actor)) condition = "unloaded";
    const auto root = reinterpret_cast<std::uintptr_t>(physicsActorRoot(actor));
    if (!condition.empty()) {
        binding.ready = false; binding.observation.invalidate();
        binding.observation.root = 0;
        if (binding.condition != condition) binding.delivered = false;
        binding.condition = condition;
        if (!binding.delivered) physicsEvent(actor, condition);
        return;
    }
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
    for (const auto& name : binding.names) values.push_back(morphs->GetBodyMorphs(skeeReference(actor), name.c_str()));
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
        claw::appearance::runtime.invalidateSurfaceAudit(actor->GetFormID());
        morphs->ApplyBodyMorphs(skeeReference(actor), false);
        if (!currentOwner(actor) || actor->GetRace() != beastRace || reinterpret_cast<std::uintptr_t>(physicsActorRoot(actor)) != root) {
            if (currentOwner(actor)) observePhysicsContext(actor, state->second);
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

claw::Morphs ownMorphSnapshot(RE::Actor* actor) {
    struct Visitor final : IBodyMorphInterface::MorphValueVisitor {
        claw::Morphs values;
        std::exception_ptr error;
        void Visit(::TESObjectREFR*, const char* name, const char* key, float value) noexcept override {
            if (error) return;
            try {
                if (!name || !key) throw std::runtime_error("null morph name/key in SKEE snapshot");
                claw::observeOwnMorph(values, name, key, value, claw::morphKey);
            } catch (...) { error = std::current_exception(); }
        }
    } visitor;
    morphs->VisitMorphValues(skeeReference(actor), visitor);
    if (visitor.error) std::rethrow_exception(visitor.error);
    return std::move(visitor.values);
}

void captureSources(RE::Actor* actor, claw::MorphLink& link, claw::Sex boundSex, claw::HumanTraits& humanTraits) {
    const auto* base = actor->GetActorBase();
    if (!base || (base->GetSex() != RE::SEX::kMale && base->GetSex() != RE::SEX::kFemale))
        throw std::runtime_error("actor has no readable NPC sex");
    const auto currentSex = base->GetSex() == RE::SEX::kFemale ? claw::Sex::female : claw::Sex::male;
    if (const auto error = link.bindingError(boundSex, currentSex); !error.empty()) throw std::runtime_error(std::string(error));
    if (!beastRace) if (auto* data = RE::TESDataHandler::GetSingleton())
        beastRace = data->LookupForm<RE::TESRace>(0xCDD84, "Skyrim.esm");
    const auto* race = actor->GetRace();
    if (!beastRace || !race) throw std::runtime_error("current race unavailable for human trait capture");
    // Capture only while actually human. Never infer human history from a born
    // wolf's base NPC, or recapture FaceData after the transformation.
    auto stagedTraits = humanTraits;
    if (stagedTraits.observed() && (stagedTraits.npc != base->GetFormID() || stagedTraits.sex != boundSex)) stagedTraits = {};
    if (claw::humanSourceEligible(beastRace->GetFormID(), race->GetFormID(), race->HasKeywordString("ActorTypeNPC"))) {
        using M = RE::TESNPC::FaceData::Morphs;
        static_assert(M::kNose_LongShort == 0 && M::kJaw_NarrowWide == 3 && M::kJaw_ForwardBack == 4 &&
            M::kChin_NarrowWide == 14 && M::kChin_UnderbiteOverbite == 16);
        const auto* faceNPC = base->GetRootFaceNPC();
        const auto* face = faceNPC ? faceNPC->faceData : nullptr;
        const auto height = claw::humanReferenceHeight(base->height,
            race->data.height[static_cast<std::size_t>(currentSex)],
            static_cast<float>(actor->GetReferenceRuntimeData().refScale));
        stagedTraits.observe(race->GetFormID(), base->GetFormID(), faceNPC ? faceNPC->GetFormID() : 0,
            currentSex, height, [face](std::uint32_t slot) -> std::optional<float> {
                return face ? std::optional<float>{face->morphs[slot]} : std::nullopt;
            });
    }
    const auto previous = ownMorphSnapshot(actor);
    if (const auto conflict = link.sourceConflict(previous); !conflict.empty())
        throw std::runtime_error("human source overlaps an existing CLAW-owned output; clear before rebinding: " + conflict);
    link.captureActor([actor](std::string_view name) { return morphs->GetBodyMorphs(skeeReference(actor), name.data()); },
        base->weight, [&](std::string_view source) { return stagedTraits.input(source, boundSex); });
    humanTraits = std::move(stagedTraits);
}

bool readback(RE::Actor* actor, const claw::Morphs& expected) {
    try { return claw::verifyOwnedMorphs(expected, ownMorphSnapshot(actor), epsilon); }
    catch (const std::exception&) { return false; }
}

claw::VRBodyInput vrBodyInput(RE::Actor* actor, const State& state, bool beast, const TargetModelSample* worldModel) {
    if (!REL::Module::IsVR() || actor != RE::PlayerCharacter::GetSingleton()) return {};
    const auto* base = actor->GetActorBase();
    if (!base) return {};
    const bool loaded = actor->Is3DLoaded();
    claw::VRBodyInput actual{enabled.load(), true, beast, static_cast<int>(base->GetSex()),
        state.runtimeSerial, epoch.load(), reinterpret_cast<std::uintptr_t>(actor->GetRace()),
        loaded ? reinterpret_cast<std::uintptr_t>(actor->Get3D(false)) : 0,
        loaded ? reinterpret_cast<std::uintptr_t>(actor->Get3D(true)) : 0};
    actual.actorWeight = base->weight;
    static_assert(claw::vrBipedSlotCount == RE::BIPED_OBJECTS::kTotal);
    if (actual.enabled && beast && loaded) {
        // SKEE VisitBipedNodes traverses these two tables in each view; a fresh
        // part can arrive beneath an unchanged skeleton root. Main-task only.
        for (std::size_t view = 0; view < 2; ++view) {
            const auto biped = actor->GetBiped(view != 0);
            if (!biped) continue;
            const auto offset = view * 2 * claw::vrBipedSlotCount;
            for (std::size_t slot = 0; slot < claw::vrBipedSlotCount; ++slot) {
                actual.partClones[offset + slot] = reinterpret_cast<std::uintptr_t>(biped->objects[slot].partClone.get());
                actual.partClones[offset + claw::vrBipedSlotCount + slot] = reinterpret_cast<std::uintptr_t>(biped->bufferedObjects[slot].partClone.get());
            }
        }
        if (worldModel && reinterpret_cast<std::uintptr_t>(worldModel->root.get()) == actual.thirdRoot)
            for (std::size_t i = 0; i < actual.worldRoles.size(); ++i)
                actual.worldRoles[i] = reinterpret_cast<std::uintptr_t>(worldModel->roles[i].get());
    }
    return actual;
}

#include "VRPlayerRig.inl"

bool clearOwnMorphs(RE::Actor* actor) {
    // Snapshot first, then mutate only this exact key. Removed/custom names do
    // not depend on whichever matrix or compiled public list is installed now.
    try {
        return claw::clearOwnedMorphs(ownMorphSnapshot(actor), [actor](const std::string& name) {
            morphs->ClearMorph(skeeReference(actor), name.c_str(), claw::morphKey);
        }, [actor] { return ownMorphSnapshot(actor); }, epsilon);
    } catch (const std::exception&) { return false; }
}

void refreshActor(RE::Actor* actor, bool force = false) {
    // Called exclusively from a task. Do not move this into a native/event/timer.
    if (!currentOwner(actor) || !actor->GetActorBase()) return;
    if (!beastRace) if (auto* data = RE::TESDataHandler::GetSingleton())
        beastRace = data->LookupForm<RE::TESRace>(0xCDD84, "Skyrim.esm");
    const auto* currentRace = actor->GetRace();
    const bool beast = beastRace && currentRace == beastRace; // current race, never NPC base race
    const bool human = claw::humanSourceEligible(beastRace ? beastRace->GetFormID() : 0,
        currentRace ? currentRace->GetFormID() : 0, currentRace && currentRace->HasKeywordString("ActorTypeNPC"));
    const auto actorSex = actor->GetActorBase()->GetSex();
    const bool defaultDeclared = (actorSex == RE::SEX::kMale || actorSex == RE::SEX::kFemale) &&
        (morphProfiles.defaultFor(actorSex == RE::SEX::kFemale ? claw::Sex::female : claw::Sex::male) ||
         bodyFamilyBindings.hasSex(actorSex == RE::SEX::kFemale ? claw::Sex::female : claw::Sex::male));
    State* state = stateFor(actor, beast || defaultDeclared);
    if (!state || state->quarantined || !boundTo(*state, actor)) return;
    if (!observePhysicsContext(actor, *state)) state->physicsAuthority.reject(claw::PhysicsRejection::identity);
    if (actorSex != RE::SEX::kMale && actorSex != RE::SEX::kFemale) {
        if (state->vrBody) { state->vrBody.reset(); collectPins(); }
        logError(*state, "actor has no readable NPC sex"); return;
    }
    std::optional<claw::VRBodyLease> vrLease;
    std::optional<TargetModelSample> vrTargetModel;
    if (REL::Module::IsVR() && actor == RE::PlayerCharacter::GetSingleton()) {
        if (!state->vrBody) state->vrBody = std::make_unique<claw::VRBodyState>();
        if (beast) vrTargetModel = sampleTargetModel(actor);
        auto& policy = *state->vrBody;
        const auto graphTransition = policy.observe(vrBodyInput(actor, *state, beast, vrTargetModel ? &*vrTargetModel : nullptr));
        if (graphTransition.changed || vrBodyRetention.runtime != state->runtimeSerial || vrBodyRetention.world != epoch) {
            const auto roots = policy.roots();
            for (std::size_t i = 0; i < vrBodyRetention.graphs.size(); ++i)
                vrBodyRetention.graphs[i].reset(i < roots.count ? reinterpret_cast<RE::NiAVObject*>(roots.identities[i]) : nullptr);
            const auto& parts = policy.parts();
            for (std::size_t i = 0; i < vrBodyRetention.parts.size(); ++i)
                vrBodyRetention.parts[i].reset(reinterpret_cast<RE::NiAVObject*>(parts[i]));
            const auto& worldRoles = policy.input().worldRoles;
            for (std::size_t i = 0; i < vrBodyRetention.worldRoles.size(); ++i)
                vrBodyRetention.worldRoles[i].reset(reinterpret_cast<RE::BSGeometry*>(worldRoles[i]));
            vrBodyRetention.actor = actor->GetFormID();
            vrBodyRetention.runtime = state->runtimeSerial; vrBodyRetention.world = epoch;
        }
        if (graphTransition.reapply) state->dirty = true;
        vrLease = policy.lease();
    } else state->vrBody.reset();
    const auto desiredSex = actorSex == RE::SEX::kFemale ? claw::Sex::female : claw::Sex::male;
    const bool bindingMismatch = !state->link.bindingError(state->sex, desiredSex).empty();
    if (bindingMismatch) revokeSourceBootstrap(*state);
    if (REL::Module::IsVR() && actor == RE::PlayerCharacter::GetSingleton()) {
        vrPlayerRig.refresh(RE::PlayerCharacter::GetSingleton(),
            beast && vrLease.has_value() && !bindingMismatch && !state->suppressed,
            actorSex == RE::SEX::kFemale, vrTargetModel ? &*vrTargetModel : nullptr,
            state->runtimeSerial, epoch.load(), vrLease ? vrLease->generation : 0);
    }
    const auto* weightBase = actor->GetActorBase();
    const float rawNPCWeight = weightBase ? weightBase->weight : std::numeric_limits<float>::quiet_NaN();
    const float observedWeight = std::isfinite(rawNPCWeight) && rawNPCWeight >= 0 && rawNPCWeight <= 100 ? rawNPCWeight / 100.0F : -1.0F;
    if (beast) state->beastWeight = observedWeight;
    else if (human) { state->humanWeight = observedWeight; state->observedHuman = true; revokeSourceBootstrap(*state); }
    if (!actor->Is3DLoaded() || !actor->Get3D(false)) { claw::appearance::runtime.restore(actor); state->status = Status::unloaded; state->dirty = true; return; }
    if (human && !bindingMismatch) claw::appearance::runtime.captureHuman(actor);
    if (!beast || state->suppressed || bindingMismatch) claw::appearance::runtime.restore(actor);
    if (!morphs) { logError(*state, "SKEE BodyMorph API is unavailable", Status::providerUnavailable); return; }
    // Human coefficients already include the provider's weight interpolation.
    // Re-read during both forms: source deletion/zero must not revive cached values.
    std::string sourceError(state->link.bindingError(state->sex, desiredSex));
    if (state->link.enabled() && !bindingMismatch) {
        try {
            captureSources(actor, state->link, state->sex, state->humanTraits);
            const auto unavailable = state->humanTraits.unavailable(state->link, state->sex);
            if (unavailable != state->humanTraitWarning) {
                if (!unavailable.empty()) SKSE::log::warn("CLAW actor {:08X}: unavailable human traits use neutral inputs: {}", actor->GetFormID(), unavailable);
                state->humanTraitWarning = unavailable;
            }
            if (state->adoptedDefault && !state->sourceRevoked) for (const auto& [name, value] : state->link.sourceValues) {
                if (claw::morphSourceKind(name) != 0) continue;
                (void)value;
                if (value != 0 || morphs->HasBodyMorphName(skeeReference(actor), name.c_str())) { revokeSourceBootstrap(*state); break; }
            }
        } catch (const std::exception& error) { sourceError = error.what(); }
    }
    const auto root = reinterpret_cast<std::uintptr_t>(actor->Get3D(false));
    if (!beast || state->suppressed || bindingMismatch) {
        bool hasOwnValue = false;
        // Zero-valued names can still affect a provider's aggregate policy.
        try { hasOwnValue |= !ownMorphSnapshot(actor).empty(); }
        catch (const std::exception&) { hasOwnValue = true; }
        if (force || state->dirty || hasOwnValue || state->lastRoot != root) {
            claw::appearance::runtime.invalidateSurfaceAudit(actor->GetFormID());
            if (!clearOwnMorphs(actor)) { logError(*state, "own-key cleanup readback failed"); return; }
            morphs->ApplyBodyMorphs(skeeReference(actor), false);
            invalidatePhysics(actor->GetFormID());
        }
        state->status = state->suppressed ? Status::cleared : Status::human;
        state->error.clear(); state->cache.clear(); state->lastRoot = root; state->dirty = false;
        if (!sourceError.empty()) logError(*state, sourceError); // Cleanup already completed.
        return;
    }
    if (!sourceError.empty()) { logError(*state, sourceError); return; }
    if (state->sex != desiredSex) revokeSourceBootstrap(*state);
    const bool linked = state->link.enabled();
    float weight = -1; // Linked mode never interpolates output; explicit input was captured above.
    claw::Morphs expected;
    try {
        expected = claw::resolveMorphs(state->link, desiredSex, [&] {
            if (!catalog.valid()) throw std::runtime_error("CLAW preset catalog is invalid or empty");
            const auto otherSex = desiredSex == claw::Sex::male ? claw::Sex::female : claw::Sex::male;
            // A retained independent choice can predate a sex change in linked mode.
            if (state->preset.empty() || state->sex != desiredSex || catalog.find(state->preset, otherSex)) {
                const auto identity = std::to_string(saveNamespace) + "/" + std::to_string(state->identity);
                const auto* preset = catalog.choose(identity, desiredSex);
                if (!preset) throw std::runtime_error("no presets for this actor's sex");
                state->preset = preset->name; state->sex = desiredSex; state->dirty = true;
            }
            const auto* preset = catalog.find(state->preset, desiredSex);
            if (!preset) throw std::runtime_error("saved preset missing or has wrong family: " + state->preset);
            weight = actor->GetActorBase()->weight;
            return claw::interpolate(*preset, weight);
        });
    }
    catch (const std::exception& error) { logError(*state, error.what()); return; }
    // Stored coefficient readback alone cannot establish that a wolf model
    // exists (custom NPC skins can omit its armature). Observe on every beast
    // refresh, including matching coefficients under an unchanged world root.
    const auto modelWorld = epoch.load(), modelRuntime = state->runtimeSerial;
    const auto* modelBase = actor->GetActorBase();
    const auto targetModel = vrTargetModel ? std::move(*vrTargetModel) : sampleTargetModel(actor);
    const auto modelCurrent = [&](const TargetModelSample& sampled) {
        return enabled && modelWorld == epoch.load() && state->runtimeSerial == modelRuntime &&
            currentOwner(actor) && boundTo(*state, actor) && modelBase && actor->GetActorBase() == modelBase &&
            modelBase->GetSex() == actorSex && actor->GetRace() == beastRace && actor->Is3DLoaded() &&
            actor->Get3D(false) == targetModel.root.get() && reinterpret_cast<std::uintptr_t>(targetModel.root.get()) == root &&
            (!vrLease || (state->vrBody && state->vrBody->current(*vrLease, vrBodyInput(actor, *state, true, &sampled))));
    };
    const auto requireTargetModel = [&](const claw::TargetModelObservation& actual, bool current) {
        const auto availability = claw::targetModelAvailability(actual, current);
        if (availability == claw::TargetModelAvailability::ready) return true;
        state->dirty = true;
        invalidatePhysics(actor->GetFormID());
        if (availability == claw::TargetModelAvailability::missing || availability == claw::TargetModelAvailability::ambiguous)
            state->physicsAuthority.requireModel(false);
        else if (availability == claw::TargetModelAvailability::indeterminate)
            deferPhysicsTargetModel(actor->GetFormID());
        const auto status = availability == claw::TargetModelAvailability::changed ? Status::pending :
            availability == claw::TargetModelAvailability::unloaded ? Status::unloaded : Status::error;
        logError(*state, claw::targetModelDiagnostic(actual, current), status);
        return false;
    };
    if (!requireTargetModel(targetModel.observation, modelCurrent(targetModel))) return;
    const bool matching = readback(actor, expected);
    if (force || state->dirty || state->lastRoot != root || (!linked && state->lastWeight != weight) || !matching) {
        state->status = Status::pending;
        claw::appearance::runtime.invalidateSurfaceAudit(actor->GetFormID());
        if (!clearOwnMorphs(actor)) { logError(*state, "own-key preparation readback failed"); return; }
        // Recheck race/model immediately before writes; all operations stay on this main-thread task.
        const auto vrBeforeWrite = vrLease ? std::optional{sampleTargetModel(actor)} : std::nullopt;
        const auto& beforeWrite = vrBeforeWrite ? *vrBeforeWrite : targetModel;
        if (!requireTargetModel(beforeWrite.observation, modelCurrent(beforeWrite))) return;
        for (const auto& [name, value] : expected) if (value != 0)
            morphs->SetMorph(skeeReference(actor), name.c_str(), claw::morphKey, value);
        morphs->ApplyBodyMorphs(skeeReference(actor), false);
        invalidatePhysics(actor->GetFormID());
        if (!readback(actor, expected)) { logError(*state, "SKEE own morph readback differs from requested values"); return; }
    }
    auto& appearance = claw::appearance::runtime;
    claw::appearance::CoatValues coatOutputs;
    if (coatMatrix) {
        coatOutputs = coatMatrix->evaluate(appearance.humanColours(actor->formID),
            claw::appearance::coatSeed(saveNamespace, state->identity));
    }
    (void)appearance.applyWolf(actor, appearanceOverrides, saveNamespace, state->identity, std::move(coatOutputs));
    // Provider/model updates may replace parts without replacing the skeleton.
    // Reobserve after side effects; neither stale geometry nor a coat bool can
    // publish applied. Optional/missing first-person roles are not requirements.
    const auto finalModel = sampleTargetModel(actor);
    const bool sameModel = finalModel.root == targetModel.root && finalModel.roles == targetModel.roles;
    if (!requireTargetModel(finalModel.observation, sameModel && modelCurrent(finalModel))) return;
    state->sex = desiredSex; state->cache = std::move(expected); state->lastRoot = root; state->lastWeight = weight;
    state->dirty = false; state->status = Status::applied; state->error.clear();
}

void scan() {
    std::lock_guard lock(mutex);
    collectPins();
    if (!enabled) return;
    checkRuntimeInstances();
    claw::appearance::runtime.retryPendingRollbacks();
    for (auto it = physicsPopulationBlocked.begin(); it != physicsPopulationBlocked.end();) {
        const auto state = states.find(it->first);
        if (state == states.end() || state->second.runtimeSerial != it->second) it = physicsPopulationBlocked.erase(it);
        else ++it;
    }
    if (!beastRace) {
        if (auto* data = RE::TESDataHandler::GetSingleton())
            beastRace = data->LookupForm<RE::TESRace>(0xCDD84, "Skyrim.esm");
    }
    if (!beastRace) { SKSE::log::error("WerewolfBeastRace unavailable; distribution disabled"); return; }
    std::set<RE::FormID> actors;
    if (auto* player = RE::PlayerCharacter::GetSingleton()) actors.insert(player->GetFormID());
    if (auto* processes = RE::ProcessLists::GetSingleton()) {
        processes->ForEachHighActor([&](auto&& value) {
            auto* actor = highActorPointer(value);
            if (actor && actors.size() < maxActors) actors.insert(actor->GetFormID());
            return RE::BSContainer::ForEachResult::kContinue;
        });
    }
    for (const auto& [id, state] : states) { (void)state; actors.insert(id); }
    for (const auto id : actors) {
        auto* actor = RE::TESForm::LookupByID<RE::Actor>(id);
        refreshActor(actor);
        observePhysics(actor);
        offerSourceBootstrap(actor);
    }
    if (physicsPopulationEnabled) {
        unsigned emitted{};
        for (const auto& [id, state] : states) {
            if (emitted >= 16) break;
            if (!state.runtimeSerial || state.quarantined || physicsBindings.contains(id)) continue;
            if (state.physicsAuthority.engaged()) continue; // Released/rejected history needs explicit fresh qualification.
            const auto blocked = physicsPopulationBlocked.find(id);
            if (blocked != physicsPopulationBlocked.end() && blocked->second == state.runtimeSerial) continue;
            const auto witness = std::as_const(state.runtimeHandle).get();
            auto* actor = witness.get();
            if (!actor || actor != state.runtimePointer || !currentOwner(actor) || actor->GetRace() != beastRace ||
                !actor->Is3DLoaded() || !physicsActorRoot(actor)) continue;
            if (auto* source = SKSE::GetModCallbackEventSource()) {
                SKSE::ModCallbackEvent event;
                event.eventName = "CLAWPhysics_Candidate"; event.strArg = "known-loaded-beast";
                event.numArg = 0; event.sender = actor; source->SendEvent(&event); ++emitted;
            }
        }
    }
    collectPins();
}

void disarmInitialWorld(claw::InitialWorldDisarm reason, bool invalidateWorld = false) {
    bool changed{};
    {
        std::lock_guard lock(initialWorldMutex);
        changed = initialWorld.disarm(reason);
        if (invalidateWorld) { enabled = false; ++epoch; }
    }
    if (vrRuntime && changed) SKSE::log::info("CLAW initial VR world fallback disarmed: {}", claw::initialWorldName(reason));
}

// Caller owns actor-state mutex. Both authoritative NewGame and the initial VR
// fallback create exactly this fresh session; neither uses post-load state.
void resetNewGameSession() {
    states.clear(); requestChannels.clear(); physicsBindings.clear(); physicsRegistrationRequests.clear(); saveNamespace = newNamespace(); nextIdentity = 1;
    physicsSessionAuthorized = false; physicsPopulationEnabled = false; physicsPopulationBlocked.clear();
    obodySourcePopulationEnabled = false;
}

void notifyLoaded(std::uint64_t token);

claw::InitialWorldObservation initialWorldObservation(std::uint64_t token) {
    // Called only in an SKSE main task, outside actor-state/policy locks. UI
    // lookups may acquire engine locks and must not run under either mutex.
    claw::InitialWorldObservation result;
    result.epoch = token; result.vr = vrRuntime;
    if (auto* ui = RE::UI::GetSingleton()) {
        result.uiAvailable = true;
        result.blockedMenu = ui->GameIsPaused() || ui->IsModalMenuOpen();
        for (const auto menu : {"Main Menu", "Loading Menu", "RaceSex Menu", "MessageBoxMenu",
                               "CalibrationOptionMenu", "LoadWaitSpinner", "Mist Menu", "Fader Menu", "Console"})
            if (ui->IsMenuOpen(menu)) result.blockedMenu = true;
    }
    result.worldRoot = reinterpret_cast<std::uintptr_t>(RE::Main::WorldRootNode());
    if (auto* player = RE::PlayerCharacter::GetSingleton()) {
        result.player = reinterpret_cast<std::uintptr_t>(player);
        result.playerForm = player->GetFormID();
        result.playerRoot = reinterpret_cast<std::uintptr_t>(player->Is3DLoaded() ? player->Get3D(false) : nullptr);
        if (auto* cell = player->GetParentCell()) {
            result.cell = reinterpret_cast<std::uintptr_t>(cell); result.cellForm = cell->GetFormID();
            result.cellAttached = cell->IsAttached();
            const auto* editor = cell->GetFormEditorID();
            result.cellIdentified = editor && *editor;
            result.playroom = result.cellIdentified && std::string_view(editor) == "VRPlayroom01";
        }
    }
    return result;
}

std::optional<std::uint64_t> tryInitialWorld(std::uint64_t token) {
    if (!vrRuntime) return {};
    std::uint64_t revision{};
    bool inspect{};
    {
        std::lock_guard lock(initialWorldMutex);
        revision = initialWorld.revision();
        inspect = initialWorld.pending() && initialWorld.stage() == claw::InitialWorldStage::complete;
    }
    claw::InitialWorldObservation observed;
    observed.epoch = token;
    if (inspect) observed = initialWorldObservation(token);
    claw::InitialWorldCheck result;
    bool report{};
    {
        std::lock_guard lock(initialWorldMutex);
        result = initialWorld.observe(observed, revision, !enabled && token == epoch);
        report = result != initialWorldLastCheck;
        initialWorldLastCheck = result;
    }
    if (report) SKSE::log::info("CLAW initial VR world check: {} epoch={} player={:08X} cell={:08X}",
        claw::initialWorldName(result), token, observed.playerForm, observed.cellForm);
    if (result != claw::InitialWorldCheck::ready) return {};

    // Refresh all engine predicates before taking our locks. Commit then checks
    // the original queued epoch and menu revision again; getters never activate.
    const auto refreshed = initialWorldObservation(token);
    std::uint64_t activeEpoch{};
    {
        std::lock_guard stateLock(mutex);
        std::lock_guard policyLock(initialWorldMutex);
        if (initialWorld.commit(refreshed, revision, !enabled && token == epoch)) {
            resetNewGameSession();
            enabled = true; activeEpoch = ++epoch;
        }
    }
    if (!activeEpoch) {
        SKSE::log::info("CLAW initial VR world commit refused: epoch/menu/world changed");
        return {};
    }
    SKSE::log::info("CLAW initial VR world activated after matching observations: epoch={} player={:08X} cell={:08X}",
        activeEpoch, refreshed.playerForm, refreshed.cellForm);
    notifyLoaded(activeEpoch);
    return activeEpoch;
}

void queueScan() {
    bool probe{};
    if (vrRuntime && !enabled) { std::lock_guard lock(initialWorldMutex); probe = initialWorld.pending(); }
    if (!tasks || (!enabled && !probe) || scanPending.exchange(true)) return;
    const auto token = epoch.load();
    tasks->AddTask([token] {
        auto activeToken = token;
        if (!enabled && token == epoch) if (const auto activated = tryInitialWorld(token)) activeToken = *activated;
        if (enabled && activeToken == epoch) scan();
        scanPending = false;
    });
}

#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
void queuePhysicsPoseScan() {
    static std::atomic<bool> pending{};
    if (!enabled || !tasks || pending.exchange(true)) return;
    const auto token = epoch.load();
    tasks->AddTask([token] {
        pending = false;
        std::lock_guard lock(mutex);
        if (!enabled || token != epoch) return;
        static RE::FormID captureCursor{}, deliveryCursor{};
        const auto visitOne = [token](RE::FormID& cursor, bool retry) {
            auto next = physicsBindings.upper_bound(cursor);
            for (std::size_t left = physicsBindings.size(); left; --left) {
                if (next == physicsBindings.end()) next = physicsBindings.begin();
                auto& [id, binding] = *next++;
                if (!binding.active || !binding.ready || binding.fitPending || binding.needsFit ||
                    binding.observation.dirty || binding.world != token || !binding.condition.empty()) continue;
                if (retry ? binding.delivered || binding.poseOffer.claimed : !binding.delivered) continue;
                const auto state = states.find(id);
                const auto actor = std::as_const(binding.actor).get();
                if (state == states.end() || !actor || actor.get() != binding.pointer || !currentOwner(actor.get()) ||
                    !boundTo(state->second, actor.get()) || state->second.quarantined ||
                    state->second.runtimeSerial != binding.runtime ||
                    !state->second.physicsAuthority.publishable(physicsOwner(state->second), binding.authorityRevision) ||
                    actor->GetRace() != beastRace || !actor->Is3DLoaded()) continue;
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
}
#endif

void queueActor(RE::FormID id, bool force = false) {
    if (!id || !tasks) return;
    std::uint64_t token;
    {
        std::lock_guard lock(mutex);
        token = epoch.load();
        claw::appearance::runtime.invalidateSurfaceAudit(id);
        // Revoke the cached offer before Papyrus can write or acknowledge it
        // while a force refresh is still waiting for its main-task graph read.
        if (force) invalidatePhysics(id);
    }
    tasks->AddTask([id, force, token] {
        std::lock_guard lock(mutex);
        if (!enabled || token != epoch) return;
        // Events carrying only an ID are rescan hints, never actor-specific intent.
        refreshActor(RE::TESForm::LookupByID<RE::Actor>(id), force);
        observePhysics(RE::TESForm::LookupByID<RE::Actor>(id));
        offerSourceBootstrap(RE::TESForm::LookupByID<RE::Actor>(id));
    });
}

class Events final : public RE::BSTEventSink<RE::TESObjectLoadedEvent>,
                     public RE::BSTEventSink<RE::TESSwitchRaceCompleteEvent>,
                     public RE::BSTEventSink<SKSE::NiNodeUpdateEvent>,
                     public RE::BSTEventSink<SKSE::ModCallbackEvent>,
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
                     public RE::BSTEventSink<RE::TESEquipEvent>,
#endif
                     public RE::BSTEventSink<RE::MenuOpenCloseEvent> {
public:
    RE::BSEventNotifyControl ProcessEvent(const RE::MenuOpenCloseEvent* event, RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override {
        // Event payload -> pure history only. Engine readiness is read by the
        // existing timer's main task, never by this callback or the timer thread.
        if (vrRuntime && event && (event->menuName == "Main Menu" || event->menuName == "Loading Menu")) {
            claw::InitialWorldStage stage;
            claw::InitialWorldDisarm reason;
            bool changed{};
            {
                std::lock_guard lock(initialWorldMutex);
                const auto revision = initialWorld.revision();
                initialWorld.menu(event->menuName == "Main Menu" ? claw::InitialWorldMenu::main : claw::InitialWorldMenu::loading, event->opening);
                changed = initialWorld.revision() != revision;
                stage = initialWorld.stage(); reason = initialWorld.disarmReason();
            }
            if (changed) SKSE::log::info("CLAW initial VR world menu: {} fallback={}",
                claw::initialWorldName(stage), claw::initialWorldName(reason));
        }
        return RE::BSEventNotifyControl::kContinue;
    }
    RE::BSEventNotifyControl ProcessEvent(const RE::TESObjectLoadedEvent* event, RE::BSTEventSource<RE::TESObjectLoadedEvent>*) override {
        if (event) queueActor(event->formID, true);
        return RE::BSEventNotifyControl::kContinue;
    }
    RE::BSEventNotifyControl ProcessEvent(const RE::TESSwitchRaceCompleteEvent* event, RE::BSTEventSource<RE::TESSwitchRaceCompleteEvent>*) override {
        if (event && event->subject) queueActor(event->subject->formID, true);
        return RE::BSEventNotifyControl::kContinue;
    }
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
    RE::BSEventNotifyControl ProcessEvent(const RE::TESEquipEvent* event, RE::BSTEventSource<RE::TESEquipEvent>*) override {
        if (vrRuntime && event && event->actor && event->actor->formID == 0x14 &&
            (event->baseObject == claw::stockContactForms.item || (event->baseObject & 0xFFFFFF) == claw::equippedContactItem)) {
            bool observed{};
            {
                std::lock_guard lock(mutex);
                const auto found = physicsBindings.find(event->actor->formID);
                observed = found != physicsBindings.end() && found->second.pointer == event->actor.get() && found->second.active;
                if (observed) invalidatePhysics(event->actor->formID);
            }
            if (observed) queueActor(event->actor->formID);
        }
        return RE::BSEventNotifyControl::kContinue;
    }
#endif
    RE::BSEventNotifyControl ProcessEvent(const SKSE::NiNodeUpdateEvent* event, RE::BSTEventSource<SKSE::NiNodeUpdateEvent>*) override {
        // A node notification caused by our own update must not create an
        // update->notification->update loop. Root changes/readback still refresh.
        if (event && event->reference) queueActor(event->reference->formID);
        return RE::BSEventNotifyControl::kContinue;
    }
    RE::BSEventNotifyControl ProcessEvent(const SKSE::ModCallbackEvent* event, RE::BSTEventSource<SKSE::ModCallbackEvent>*) override {
        if (event && event->sender && event->eventName == "Obody_ApplyMorph") queueActor(event->sender->formID, true);
        return RE::BSEventNotifyControl::kContinue;
    }
} events;

// Versioned little-endian records, no serialized compiler padding or pointers.
using Bytes = std::vector<std::uint8_t>;
void u32(Bytes& out, std::uint32_t value) { for (int shift = 0; shift < 32; shift += 8) out.push_back(static_cast<std::uint8_t>(value >> shift)); }
void u64(Bytes& out, std::uint64_t value) { u32(out, static_cast<std::uint32_t>(value)); u32(out, static_cast<std::uint32_t>(value >> 32)); }
void string(Bytes& out, const std::string& value) { u32(out, static_cast<std::uint32_t>(value.size())); out.insert(out.end(), value.begin(), value.end()); }
struct Reader {
    const Bytes& data; std::size_t offset{};
    std::uint32_t u32() {
        if (data.size() - offset < 4) throw std::runtime_error("truncated serialized integer");
        std::uint32_t value{};
        for (int shift = 0; shift < 32; shift += 8) value |= static_cast<std::uint32_t>(data[offset++]) << shift;
        return value;
    }
    std::uint64_t u64() { const auto low = u32(); return low | (static_cast<std::uint64_t>(u32()) << 32); }
    std::string string() {
        const auto length = u32();
        if (length > 160 || length > data.size() - offset) throw std::runtime_error("invalid serialized string length");
        std::string result(data.begin() + offset, data.begin() + offset + length); offset += length; return result;
    }
};

void save(SKSE::SerializationInterface* interface) {
    std::lock_guard lock(mutex);
    Bytes session; u64(session, saveNamespace); u64(session, nextIdentity);
    if (!interface->WriteRecord(sessionRecord, 1, session.data(), static_cast<std::uint32_t>(session.size()))) SKSE::log::error("Session serialization failed");
    for (const auto& [id, state] : states) {
        auto savedLink = state.link;
        std::string normalizationError;
        if (!savedLink.canonicalize(state.sex, &normalizationError)) {
            SKSE::log::error("CLAW actor {:08X} cannot save invalid morph link: {}", id, normalizationError);
            continue;
        }
        // Zero is already an unavailable VM identity in record v1. Preserve hard
        // quarantine across saves without inventing a new persistence format.
        Bytes row; u32(row, id); u64(row, state.identity); u64(row, state.quarantined ? 0 : state.vmHandle); string(row, state.preset);
        u32(row, static_cast<std::uint32_t>(state.sex)); u32(row, state.suppressed ? 1 : 0);
        u32(row, static_cast<std::uint32_t>(state.cache.size()));
        for (const auto& [name, value] : state.cache) {
            string(row, name); std::uint32_t bits; std::memcpy(&bits, &value, sizeof(bits)); u32(row, bits);
        }
        string(row, savedLink.profile); u32(row, static_cast<std::uint32_t>(savedLink.rules.size()));
        for (const auto& rule : savedLink.rules) {
            claw::writeMorphRule(rule, [&](const auto& value) { string(row, value); }, [&](auto value) { u32(row, value); });
        }
        u32(row, savedLink.captured ? 1 : 0); u32(row, static_cast<std::uint32_t>(savedLink.sourceValues.size()));
        for (const auto& [name, value] : savedLink.sourceValues) {
            string(row, name); std::uint32_t bits; std::memcpy(&bits, &value, sizeof(bits)); u32(row, bits);
        }
        for (const float weight : {state.humanWeight, state.beastWeight}) {
            std::uint32_t bits; std::memcpy(&bits, &weight, sizeof(bits)); u32(row, bits);
        }
        claw::writeHumanTraits(state.humanTraits, [&](auto value) { u32(row, value); }, [&](const auto& value) { string(row, value); });
        if (!interface->WriteRecord(actorRecord, claw::actorMatrixRecordVersion, row.data(), static_cast<std::uint32_t>(row.size()))) SKSE::log::error("Actor {:08X} serialization failed", id);
    }
    claw::appearance::runtime.save(interface);
}

void revert(SKSE::SerializationInterface*) {
    disarmInitialWorld(claw::InitialWorldDisarm::revert, true);
    SKSE::log::info("CLAW lifecycle serialization-revert epoch={}", epoch.load());
    {
        std::lock_guard lock(mutex);
        claw::appearance::runtime.reset();
        states.clear(); requestChannels.clear(); physicsBindings.clear(); physicsRegistrationRequests.clear(); saveNamespace = 0; nextIdentity = 1;
        physicsSessionAuthorized = false; physicsPopulationEnabled = false; physicsPopulationBlocked.clear();
        obodySourcePopulationEnabled = false;
    }
    queuePinCollection(); // Never release the last intrusive pin on a VM callback.
}

void load(SKSE::SerializationInterface* interface) {
    disarmInitialWorld(claw::InitialWorldDisarm::serializationLoad, true);
    SKSE::log::info("CLAW lifecycle serialization-load epoch={}", epoch.load());
    std::unique_lock lock(mutex);
    claw::appearance::runtime.reset();
    states.clear(); requestChannels.clear(); physicsBindings.clear(); physicsRegistrationRequests.clear(); saveNamespace = 0; nextIdentity = 1;
    physicsSessionAuthorized = false; physicsPopulationEnabled = false; physicsPopulationBlocked.clear();
    obodySourcePopulationEnabled = false;
    std::uint32_t type{}, version{}, length{};
    bool sessionFound = false;
    std::set<std::uint64_t> identities;
    while (interface->GetNextRecordInfo(type, version, length)) {
        if (claw::appearance::runtime.loadRecord(interface, type, version, length)) continue;
        if (type != sessionRecord && type != actorRecord) continue;
        if ((version != 1 && !(type == actorRecord && (version >= 2 && version <= claw::actorMatrixRecordVersion))) ||
            length > (type == actorRecord ? claw::actorRecordByteLimit(version) : 16384U)) { SKSE::log::error("Unsupported/corrupt CLAW record"); continue; }
        Bytes bytes(length);
        if (interface->ReadRecordData(bytes.data(), length) != length) { SKSE::log::error("Truncated CLAW record"); continue; }
        try {
            Reader reader{bytes};
            if (type == sessionRecord) {
                if (sessionFound) throw std::runtime_error("duplicate session record");
                const auto loadedNamespace = reader.u64(), loadedNext = reader.u64();
                if (!loadedNamespace || !loadedNext || loadedNext == std::numeric_limits<std::uint64_t>::max() || reader.offset != bytes.size())
                    throw std::runtime_error("invalid session record");
                saveNamespace = loadedNamespace; nextIdentity = loadedNext; sessionFound = true;
                continue;
            }
            const auto oldID = reader.u32(); State state; state.identity = reader.u64();
            const auto oldHandle = reader.u64(); state.preset = reader.string();
            const auto sex = reader.u32(), suppressed = reader.u32(), count = reader.u32();
            if (sex > 1 || suppressed > 1 || count > claw::maxLinkedCacheMorphs || !state.identity || state.identity == std::numeric_limits<std::uint64_t>::max() || !identities.insert(state.identity).second)
                throw std::runtime_error("invalid actor identity/family/cache");
            state.sex = static_cast<claw::Sex>(sex); state.suppressed = suppressed != 0;
            for (std::uint32_t index = 0; index < count; ++index) {
                const auto name = reader.string(); const auto bits = reader.u32(); float value; std::memcpy(&value, &bits, sizeof(value));
                if (!claw::morphNameIdentifier(name) || !std::isfinite(value) || value < 0 || value > 1 || !state.cache.emplace(name, value).second)
                    throw std::runtime_error("invalid serialized morph");
            }
            bool scalarRebindRequired = false;
            if (version >= 2) {
                state.link.profile = reader.string(); const auto ruleCount = reader.u32();
                const std::uint32_t maxLinkEntries = claw::actorRuleLimit(version);
                if (ruleCount > maxLinkEntries) throw std::runtime_error("excessive morph link rules");
                for (std::uint32_t index = 0; index < ruleCount; ++index) {
                    state.link.rules.push_back(claw::readMorphRule(reader, version));
                }
                const auto captured = reader.u32(), sourceCount = reader.u32();
                if (captured > 1 || sourceCount > maxLinkEntries) throw std::runtime_error("invalid morph source snapshot");
                state.link.captured = captured != 0;
                for (std::uint32_t index = 0; index < sourceCount; ++index) {
                    const auto name = reader.string(); const auto bits = reader.u32(); float value; std::memcpy(&value, &bits, sizeof(value));
                    if (!state.link.sourceValues.emplace(name, value).second) throw std::runtime_error("duplicate linked source");
                }
                scalarRebindRequired = claw::legacyActorInputNeedsRebind(state.link, version);
                std::string reason;
                if (!scalarRebindRequired && !state.link.canonicalize(state.sex, &reason)) throw std::runtime_error("invalid saved morph link profile: " + reason);
            } // Old v1 state remains independent; a preset name never opts into linkage.
            if (!claw::validMorphCache(state.cache, state.sex, state.link.enabled()))
                throw std::runtime_error("invalid saved linked/independent morph cache");
            if (version >= 4) {
                for (float* weight : {&state.humanWeight, &state.beastWeight}) {
                    const auto bits = reader.u32(); std::memcpy(weight, &bits, sizeof(bits));
                    if (!std::isfinite(*weight) || (*weight != -1 && (*weight < 0 || *weight > 1)))
                        throw std::runtime_error("invalid saved NPC weight observation");
                }
            }
            if (version >= 7) {
                state.humanTraits = claw::readHumanTraits(reader);
                auto remap = [&](std::uint32_t& form) {
                    if (!form) return true;
                    RE::FormID resolved{};
                    if (!interface->ResolveFormID(form, resolved) || !resolved) return false;
                    form = resolved; return true;
                };
                if (!remap(state.humanTraits.race) || !remap(state.humanTraits.npc) || !remap(state.humanTraits.faceNPC)) {
                    state.humanTraits = {};
                    SKSE::log::warn("CLAW actor {:08X}: human trait provenance no longer resolves; snapshot invalidated", oldID);
                }
            }
            if (reader.offset != bytes.size()) throw std::runtime_error("trailing serialized actor bytes");
            if (scalarRebindRequired) {
                // Retain this actor record so a scan cannot silently adopt a
                // new default. Existing suppression survives future saves and
                // only an explicit manual policy rebind may resume linkage.
                state.link = {}; state.cache.clear(); state.suppressed = true;
                logError(state, "legacy reserved actor/human source or target rejected; linkage suppressed until explicit rebind");
            }
            RE::FormID id{};
            if (interface->ResolveFormID(oldID, id)) {
                if (!id || states.contains(id) || states.size() >= maxActors) throw std::runtime_error("duplicate/excessive actor record");
                if (!oldHandle || !interface->ResolveHandle(oldHandle, state.vmHandle) || !state.vmHandle) {
                    state.quarantined = true;
                    logError(state, "saved VM deletion identity cannot be resolved; assignment quarantined");
                }
                states.emplace(id, std::move(state));
            }
        } catch (const std::exception& error) { SKSE::log::error("CLAW co-save: {}", error.what()); }
    }
    if (!sessionFound) { states.clear(); claw::appearance::runtime.reset(); saveNamespace = newNamespace(); nextIdentity = 1; }
    // Colour records cannot outlive the Distribution identity that owns them.
    // A rejected/quarantined actor record must not become a fresh colour lease.
    claw::appearance::runtime.retainIf([](RE::FormID id, std::uint64_t identity, std::uint64_t seed) {
        const auto state = states.find(id);
        return state != states.end() && !state->second.quarantined &&
            (!identity || (identity == state->second.identity && seed == claw::appearance::coatSeed(saveNamespace, identity)));
    });
    for (const auto& [id, state] : states) { (void)id; nextIdentity = std::max(nextIdentity, state.identity + 1); }
    lock.unlock();
    queuePinCollection();
}

void deleted(RE::VMHandle handle) {
    if (!handle || !tasks) return;
    struct Receipt { RE::FormID id; std::uint64_t identity, runtime, requestOwner; RE::ActorHandle witness; RE::Actor* pointer; };
    std::vector<Receipt> receipts;
    bool quarantined = false;
    {
        std::lock_guard lock(mutex);
        for (auto& [id, state] : states) {
            if (state.vmHandle != handle) continue;
            if (!state.runtimeSerial) {
                quarantine(state, "deletion receipt for unbound saved identity; assignment quarantined");
                quarantined = true;
            } else {
                const auto pin = pins.find(state.runtimePointer);
                receipts.push_back({id, state.identity, state.runtimeSerial,
                    pin == pins.end() ? 0 : pin->second->serial, state.runtimeHandle, state.runtimePointer});
            }
        }
    }
    const auto token = epoch.load();
    for (const auto& receipt : receipts) tasks->AddTask([receipt, token] {
        if (token != epoch) return;
        std::lock_guard lock(mutex);
        const auto found = states.find(receipt.id);
        if (found == states.end() || found->second.identity != receipt.identity ||
            found->second.runtimeSerial != receipt.runtime || found->second.runtimePointer != receipt.pointer) return;
        const auto actor = receipt.witness.get();
        // VM handle format/order is not assumed unique across reuse. A late old
        // receipt cannot retire a live current actor just sharing that VM handle.
        if (actor && actor.get() != receipt.pointer) {
            quarantineOnTask(found->second, "deletion runtime witness changed; saved assignment quarantined"); return;
        }
        if (actor && !actor->IsDeleted() && RE::TESForm::LookupByID<RE::Actor>(receipt.id) == actor.get()) return;
        if (receipt.requestOwner) requestChannels.eraseOwner(receipt.id, receipt.requestOwner);
        requestChannels.eraseOwner(receipt.id, found->second.latestRequest.token.owner);
        requestChannels.eraseOwner(receipt.id, found->second.latestCoatRequest.token.owner);
        claw::appearance::runtime.forget(receipt.id);
        states.erase(found);
    });
    if (quarantined || !receipts.empty()) queuePinCollection();
}

enum class Operation { assign, clear, refresh, configureMorphLink, disableMorphLink };
bool actorRequest(RE::Actor* actor, Operation operation, std::string presetName = {}, claw::MorphLink link = {}, std::optional<claw::Sex> requiredSex = {}) {
    if (!actor || !tasks || !enabled) return false;
    const auto id = actor->formID;
    Pin owner;
    std::optional<claw::RequestToken> ticket;
    {
        std::lock_guard lock(mutex);
        if (!enabled) return false;
        if (operation == Operation::assign && !catalog.find(presetName, claw::Sex::male) && !catalog.find(presetName, claw::Sex::female)) return false;
        owner = pinActor(actor);
        if (!owner) return false;
        ticket = requests.begin(id, epoch.load(), owner->serial, owner);
        if (!ticket) return false;
        claw::appearance::runtime.invalidateSurfaceAudit(id);
        if (auto found = states.find(id); found != states.end() && boundTo(found->second, actor)) {
            if (operation != Operation::refresh) {
                revokeSourceBootstrap(found->second); found->second.adoptedDefault = false;
            }
            found->second.status = Status::pending;
            found->second.latestRequest = {*ticket, found->second.runtimeSerial};
        }
    }
    // The pool keeps an intrusive pin even if this task is disposed before the
    // native callback's final shared_ptr copy dies. Only task collection erases it.
    tasks->AddTask([id, owner = std::move(owner), ticket = *ticket, operation, presetName = std::move(presetName), link = std::move(link), requiredSex]() mutable {
        std::lock_guard lock(mutex);
        if (!enabled || !requests.owns(id, ticket, epoch.load())) return;
        auto fail = [&](std::string error) { requests.finish(id, ticket, epoch.load(), std::move(error)); };
        auto* target = owner->actor.get();
        if (!claw::mayRunActorRequest(target, RE::TESForm::LookupByID<RE::Actor>(id), target->formID == id, target->IsDeleted()) ||
            !target->GetActorBase()) { fail("original actor reference is deleted or no longer owns its FormID"); return; }
        auto* state = stateFor(target, true, false); // Explicit manual policy never adopts a population default.
        if (!state) { fail("actor identity unavailable or reference/pin state limit reached"); return; }
        if (state->quarantined || !boundTo(*state, target)) { fail("actor assignment identity is quarantined"); return; }
        if (operation != Operation::refresh) {
            // A queued scan can create/adopt State after the native callback
            // accepted this request but before this task gets its turn.
            revokeSourceBootstrap(*state); state->adoptedDefault = false;
        }
        state->latestRequest = {ticket, state->runtimeSerial};
        if (operation == Operation::assign) {
            const auto sex = target->GetActorBase()->GetSex() == RE::SEX::kFemale ? claw::Sex::female : claw::Sex::male;
            if (!beastRace || target->GetRace() != beastRace) { fail("AssignPreset requires the current WerewolfBeastRace"); return; }
            if (!catalog.find(presetName, sex)) { fail("preset family does not match actor sex"); return; }
            state->preset = presetName; state->sex = sex; state->suppressed = false; state->link = {};
        } else if (operation == Operation::configureMorphLink) {
            const auto actorSex = target->GetActorBase()->GetSex();
            if (actorSex != RE::SEX::kMale && actorSex != RE::SEX::kFemale) { fail("actor has no readable NPC sex"); return; }
            const auto sex = target->GetActorBase()->GetSex() == RE::SEX::kFemale ? claw::Sex::female : claw::Sex::male;
            if (requiredSex && *requiredSex != sex) { fail("morph family does not match the actor's readable NPC sex"); return; }
            std::string reason;
            if (!link.canonicalize(sex, &reason)) { fail("invalid morph-to-morph profile: " + reason); return; }
            if (!morphs) { fail("SKEE BodyMorph API is unavailable; previous link retained"); return; }
            auto stagedTraits = state->humanTraits;
            try { captureSources(target, link, sex, stagedTraits); }
            catch (const std::exception& error) { fail(error.what()); return; }
            state->humanTraits = std::move(stagedTraits);
            state->link = link; state->sex = sex; state->suppressed = false; // Explicit opt-in binds this readable sex.
        } else if (operation == Operation::disableMorphLink) state->link = {};
        else if (operation == Operation::clear) state->suppressed = true;
        state->dirty = true;
        refreshActor(target, true); // Use the pinned object, never a second ID lookup.
        requests.finish(id, ticket, epoch.load());
    });
    return true;
}

bool coatRequest(RE::Actor* actor, std::optional<std::string> choice) {
    if (!actor || !tasks || !enabled) return false;
    const auto id = actor->formID;
    Pin owner; std::optional<claw::RequestToken> ticket;
    {
        std::lock_guard lock(mutex);
        if (!enabled || (choice && !claw::appearance::runtime.knowsPattern(*choice))) return false;
        owner = pinActor(actor); if (!owner) return false;
        ticket = coatRequests.begin(id, epoch.load(), owner->serial, owner); if (!ticket) return false;
        claw::appearance::runtime.invalidateSurfaceAudit(id);
        if (auto found = states.find(id); found != states.end() && boundTo(found->second, actor))
            found->second.latestCoatRequest = {*ticket, found->second.runtimeSerial};
        // No body status, body ticket, policy or bootstrap lease is changed.
    }
    tasks->AddTask([id, owner = std::move(owner), ticket = *ticket, choice = std::move(choice)] {
        std::lock_guard lock(mutex);
        if (!enabled || !coatRequests.owns(id, ticket, epoch.load())) return;
        const auto fail = [&](std::string error) { coatRequests.finish(id, ticket, epoch.load(), std::move(error)); };
        auto* target = owner->actor.get();
        if (!target || !claw::mayRunActorRequest(target, RE::TESForm::LookupByID<RE::Actor>(id), target->formID == id, target->IsDeleted()) ||
            !target->GetActorBase()) { fail("original coat actor is deleted or no longer owns its FormID"); return; }
        // An early coat choice retains the ordinary automatic body-default path.
        auto* state = stateFor(target, true, true);
        if (!state || state->quarantined || !boundTo(*state, target)) { fail("coat actor identity unavailable or quarantined"); return; }
        state->latestCoatRequest = {ticket, state->runtimeSerial};
        if (choice) {
            if (!claw::appearance::runtime.setPattern(target, *choice)) { fail("coat selection unavailable or identity limit reached"); return; }
        } else claw::appearance::runtime.clearPattern(target);
        refreshActor(target, false);
        coatRequests.finish(id, ticket, epoch.load());
    });
    return true;
}

std::vector<RE::BSFixedString> presetNames(RE::StaticFunctionTag*, bool female) {
    std::lock_guard lock(mutex); std::vector<RE::BSFixedString> result;
    for (const auto& name : catalog.names(female ? claw::Sex::female : claw::Sex::male)) result.emplace_back(name);
    return result;
}

bool assignPreset(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString name) {
    return actorRequest(actor, Operation::assign, name.c_str());
}

const State* cachedState(RE::Actor* actor) {
    if (!enabled || !actor) return nullptr;
    const auto found = states.find(actor->formID);
    return found != states.end() && boundTo(found->second, actor) ? &found->second : nullptr;
}
bool requestCoatSurfaceAudit(RE::StaticFunctionTag*, RE::Actor* actor) {
    if (!actor || !tasks || !enabled) return false;
    std::unique_lock lock(mutex);
    const auto* state = cachedState(actor);
    if (!state || state->quarantined || state->status == Status::unloaded) return false;
    auto owner = pinActor(actor); if (!owner) return false;
    const auto id = actor->formID;
    const auto token = claw::appearance::runtime.beginSurfaceAudit(id); if (!token) return false;
    const auto world = epoch.load(), runtime = state->runtimeSerial;
    lock.unlock();
    auto sample = [id, token, world, runtime, owner = std::move(owner)] {
        std::lock_guard lock(mutex);
        const auto cancel = [&] { claw::appearance::runtime.cancelSurfaceAudit(id, token); };
        auto* target = owner->actor.get();
        const auto found = states.find(id);
        if (!enabled || world != epoch || found == states.end() || found->second.quarantined ||
            found->second.runtimeSerial != runtime || !boundTo(found->second, target) ||
            !claw::mayRunActorRequest(target, RE::TESForm::LookupByID<RE::Actor>(id), target && target->formID == id, !target || target->IsDeleted()) ||
            !target->Is3DLoaded() || !target->Get3D(false)) { cancel(); return; }
        (void)claw::appearance::runtime.sampleSurfaceAudit(target, token);
    };
    try { tasks->AddTask(std::move(sample)); }
    catch (...) {
        lock.lock();
        if (world == epoch) claw::appearance::runtime.cancelSurfaceAudit(id, token);
        return false;
    }
    return true;
}
RE::BSFixedString coatSurfaceAudit(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex);
    const auto* state = cachedState(actor);
    // This getter reads only plain cached data and a monotonic clock. It never
    // resolves a handle/root/material on the calling VM thread.
    return state && !state->quarantined && state->status != Status::unloaded ?
        RE::BSFixedString(claw::appearance::runtime.surfaceAudit(actor->formID)) : RE::BSFixedString{};
}
std::vector<RE::BSFixedString> coatSurfaceAuditChunks(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex);
    const auto* state = cachedState(actor);
    if (!state || state->quarantined || state->status == Status::unloaded) return {};
    // Read once: every fragment belongs to this exact cached JSON observation,
    // including one ageMs value. No queueing or scene access occurs here.
    const auto payload = claw::appearance::runtime.surfaceAudit(actor->formID);
    const auto chunks = claw::appearance::coatAuditChunks(payload);
    std::vector<RE::BSFixedString> result;
    result.reserve(chunks.size());
    for (const auto& chunk : chunks) result.emplace_back(chunk);
    return result;
}
bool hasHumanTrait(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString source) {
    std::lock_guard lock(mutex);
    const auto* state = cachedState(actor);
    return state && !state->quarantined && claw::humanTraitSource(source.c_str()) && state->humanTraits.available(source.c_str(), state->sex);
}
float humanTrait(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString source) {
    std::lock_guard lock(mutex);
    const auto* state = cachedState(actor);
    if (!state || state->quarantined || !claw::humanTraitSource(source.c_str()) || !state->humanTraits.available(source.c_str(), state->sex)) return 0.F;
    return state->humanTraits.values.at(source.c_str());
}
RE::BSFixedString appearanceStatus(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex);
    const auto* state = cachedState(actor);
    if (!state || state->quarantined) return {};
    return RE::BSFixedString(claw::appearance::runtime.status(actor->formID));
}
std::vector<RE::BSFixedString> coatPatterns(RE::StaticFunctionTag*) {
    std::lock_guard lock(mutex); std::vector<RE::BSFixedString> result;
    for (const auto& id : claw::appearance::runtime.patterns()) result.emplace_back(id);
    return result;
}
bool setCoatPattern(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString id) {
    return coatRequest(actor, std::string(id.c_str()));
}
bool clearCoatPattern(RE::StaticFunctionTag*, RE::Actor* actor) { return coatRequest(actor, std::nullopt); }
RE::BSFixedString coatPattern(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex); const auto* state = cachedState(actor);
    return state && !state->quarantined ? RE::BSFixedString(claw::appearance::runtime.pattern(actor->formID)) : RE::BSFixedString{};
}
RE::BSFixedString appliedCoatPattern(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex); const auto* state = cachedState(actor);
    return state && !state->quarantined ? RE::BSFixedString(claw::appearance::runtime.appliedPattern(actor->formID)) : RE::BSFixedString{};
}
RE::BSFixedString coatPatternStatus(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex);
    if (const auto* request = coatActorRequest(actor))
        return RE::BSFixedString(request->error.empty() ? "coat request pending" : "coat request failed: " + request->error);
    const auto* state = cachedState(actor);
    return state && !state->quarantined ? RE::BSFixedString(claw::appearance::runtime.patternStatus(actor->formID)) : RE::BSFixedString{};
}
RE::BSFixedString assigned(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex);
    const auto* state = cachedState(actor);
    return state && !state->quarantined && !state->link.enabled() ? RE::BSFixedString(state->preset) : RE::BSFixedString{};
}
RE::BSFixedString morphFamily(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex);
    const auto* state = cachedState(actor);
    return state && !state->quarantined && state->link.enabled() ? RE::BSFixedString(state->link.profile) : RE::BSFixedString{};
}
std::int32_t getStatus(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex);
    if (enabled) if (const auto* request = actorRequest(actor))
        return static_cast<std::int32_t>(request->error.empty() ? Status::pending : Status::error);
    const auto* state = cachedState(actor);
    return static_cast<std::int32_t>(state ? state->status : Status::unknown);
}
RE::BSFixedString lastError(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex);
    if (enabled) if (const auto* request = actorRequest(actor)) return RE::BSFixedString(request->error);
    const auto* state = cachedState(actor);
    return state ? RE::BSFixedString(state->error) : RE::BSFixedString{};
}
float ownMorph(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString name) {
    std::lock_guard lock(mutex);
    const auto* state = cachedState(actor);
    if (actorRequest(actor) || !state || state->quarantined || state->status != Status::applied) return 0;
    const auto value = state->cache.find(name.c_str());
    return value == state->cache.end() ? 0 : value->second;
}
float humanWeight(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex); const auto* state = cachedState(actor);
    return state && !state->quarantined ? state->humanWeight : -1.0F;
}
float beastWeight(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(mutex); const auto* state = cachedState(actor);
    return state && !state->quarantined ? state->beastWeight : -1.0F;
}
bool clearRequest(RE::StaticFunctionTag*, RE::Actor* actor) { return actorRequest(actor, Operation::clear); }
bool refreshRequest(RE::StaticFunctionTag*, RE::Actor* actor) { return actorRequest(actor, Operation::refresh); }
bool configureMorphLink(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString profile,
    std::vector<RE::BSFixedString> sources, std::vector<RE::BSFixedString> targets, std::vector<float> gains, std::vector<float> caps) {
    // Retain the established Papyrus parallel-array API bound. Family XML and
    // co-save v8 use the shared 256-rule budget without Papyrus array transport.
    if (sources.size() > 128 || targets.size() != sources.size() || gains.size() != sources.size() || caps.size() != sources.size()) return false;
    claw::MorphLink link; link.profile = profile.c_str();
    if (!claw::morphLinkIdentifier(link.profile)) return false;
    for (std::size_t index = 0; index < sources.size(); ++index)
        link.rules.push_back({sources[index].c_str(), targets[index].c_str(), gains[index], caps[index]});
    if (!link.canonicalize(claw::Sex::male)) return false;
    return actorRequest(actor, Operation::configureMorphLink, {}, std::move(link));
}
bool disableMorphLink(RE::StaticFunctionTag*, RE::Actor* actor) { return actorRequest(actor, Operation::disableMorphLink); }
bool configureMorphFamily(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString profileID) {
    std::unique_lock lock(mutex);
    const auto* profile = morphProfiles.find(profileID.c_str(), claw::Sex::male);
    if (!profile) profile = morphProfiles.find(profileID.c_str(), claw::Sex::female);
    if (!profile) return false;
    auto link = profile->link;
    const auto sex = profile->sex;
    lock.unlock();
    return actorRequest(actor, Operation::configureMorphLink, {}, std::move(link), sex);
}
std::vector<RE::BSFixedString> morphFamilies(RE::StaticFunctionTag*, bool female) {
    std::lock_guard lock(mutex); std::vector<RE::BSFixedString> result;
    for (const auto& name : morphProfiles.names(female ? claw::Sex::female : claw::Sex::male)) result.emplace_back(name);
    return result;
}

State* sourceCandidateCached(RE::Actor* actor, std::int32_t token, bool ready) {
    if (!actor || token <= 0 || !enabled || !obodySourcePopulationEnabled || !morphs || !sourceProviderReady()) return nullptr;
    const auto found = states.find(actor->formID);
    if (found == states.end()) return nullptr;
    auto& state = found->second;
    return sourcePolicyAllows(state, actor) && boundTo(state, actor) && !state.quarantined && !state.suppressed && state.adoptedDefault && state.firstSeenBeast &&
        !state.observedHuman && state.humanWeight < 0 && !state.sourceRevoked && !state.sourceClaimed && state.sourceAdvertised &&
        state.sourceToken == static_cast<std::uint32_t>(token) && state.sourceWorld == epoch &&
        state.sourceProviderEpoch == obodyProviderEpoch &&
        state.sourceRuntime == state.runtimeSerial && state.sourceSex == state.sex && state.sourceProfile == state.link.profile &&
        state.sourceRoot == state.lastRoot && state.status == Status::applied && (!ready || state.sourceReady) ? &state : nullptr;
}

bool enableOBodySourcePopulation(RE::StaticFunctionTag*, bool optIn) {
    std::lock_guard lock(mutex);
    if (optIn && (!enabled || !tasks || !morphs || !sourceProviderReady() ||
        !morphProfiles.valid() || (!morphProfiles.defaultFor(claw::Sex::male) && !morphProfiles.defaultFor(claw::Sex::female)))) return false;
    obodySourcePopulationEnabled = optIn;
    if (!optIn) for (auto& [id, state] : states) { (void)id; if (state.sourceAdvertised) revokeSourceBootstrap(state); }
    return true;
}

std::int32_t oBodySourceStatus(RE::StaticFunctionTag*) {
#if defined(CLAW_OBODY_API_HEADER)
    if (!obodyApiAvailable) return 0;
    if (!enabled || !obodyApiReady) return 1;
    if (!sourceProviderReady()) return 2;
    std::lock_guard lock(mutex);
    return obodySourcePopulationEnabled ? 4 : 3;
#else
    return 0;
#endif
}

bool requestSourceBootstrap(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t token) {
    std::unique_lock lock(mutex);
    auto* state = sourceCandidateCached(actor, token, false);
    if (!state || !tasks || state->sourceValidationPending || state->sourceReady) return false;
    auto owner = pinActor(actor);
    if (!owner) return false;
    state->sourceValidationPending = true;
    const auto id = actor->formID;
    const auto world = epoch.load();
    const auto runtime = state->runtimeSerial;
    lock.unlock();
    auto validate = [owner = std::move(owner), token, world, runtime] {
        std::lock_guard lock(mutex);
        auto* actor = owner->actor.get();
        if (world != epoch) return;
        auto* state = sourceCandidateCached(actor, token, false);
        if (!state || state->runtimeSerial != runtime || !state->sourceValidationPending) return;
        state->sourceValidationPending = false;
        if (!sourceBootstrapLive(actor, *state) || reinterpret_cast<std::uintptr_t>(actor->Get3D()) != state->sourceRoot) {
            revokeSourceBootstrap(*state); return;
        }
        state->sourceReady = true;
        sourceBootstrapEvent(actor, *state, true);
    };
    try { tasks->AddTask(std::move(validate)); }
    catch (...) {
        lock.lock();
        const auto found = states.find(id);
        if (world == epoch && found != states.end() && found->second.runtimeSerial == runtime &&
            found->second.sourceToken == static_cast<std::uint32_t>(token)) found->second.sourceValidationPending = false;
        return false;
    }
    return true;
}

bool claimSourceBootstrap(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t token) {
    std::lock_guard lock(mutex);
    auto* state = sourceCandidateCached(actor, token, true);
    if (!state) return false;
    state->sourceClaimed = true; state->sourceReady = false; // One atomic lease claim, never an OBody/SKEE transaction.
    return true;
}

// Admission is a cached VM boundary; all actor/graph/provider reads stay on the
// existing main task. The fixed caller token is never adopted from current state.
bool registerPhysics(RE::Actor* actor, std::int32_t generation,
    std::vector<RE::BSFixedString> names, RE::BSFixedString model, RE::BSFixedString evidence,
    RE::BSFixedString expectedSession, claw::PhysicsAdmission admission) {
    if (!actor || generation < 0 || !tasks || !model.c_str()[0] || !evidence.c_str()[0] ||
        std::strlen(model.c_str()) > 160 || std::strlen(evidence.c_str()) > 1024) return false;
    std::vector<std::string> ordered;
    for (const auto& name : names) ordered.emplace_back(name.c_str());
    if (!claw::validPhysicsNames(ordered)) return false;
    std::string modelName(model.c_str()), evidenceName(evidence.c_str()), session(expectedSession.c_str());
    std::unique_lock lock(mutex);
    if (!physicsSessionAuthorized || !physicsSessionMatches(expectedSession.c_str()) ||
        (admission == claw::PhysicsAdmission::initialPopulation && !physicsPopulationEnabled)) return false;
    const auto cached = states.find(actor->formID);
    if (cached == states.end() || cached->second.quarantined || !boundTo(cached->second, actor)) return false;
    auto& state = cached->second;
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
    auto pin = pinActor(actor);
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
        std::lock_guard lock(mutex);
        auto* target = pin->actor.get();
        const auto pending = physicsRegistrationRequests.find(target);
        if (pending == physicsRegistrationRequests.end() || pending->second != ticket.request) return;
        const auto cached = states.find(target->formID);
        auto finish = [&] {
            physicsRegistrationRequests.erase(target);
            if (cached != states.end()) cached->second.physicsAuthority.cancel(ticket);
            collectPins();
        };
        if (!physicsSessionAuthorized || !physicsSessionMatches(expectedSession) || ticket.owner.world != epoch || !currentOwner(target) ||
            cached == states.end() || cached->second.quarantined || !boundTo(cached->second, target) ||
            cached->second.runtimeSerial != ticket.owner.runtime || !target->GetActorBase() ||
            (ticket.admission == claw::PhysicsAdmission::initialPopulation && !physicsPopulationEnabled)) { finish(); return; }
        auto& state = cached->second;
        collectPins(); // Retire previously released contexts only on this main task.
        if (!observePhysicsContext(target, state)) { state.physicsAuthority.reject(claw::PhysicsRejection::identity); finish(); return; }
        const auto sex = target->GetActorBase()->GetSex();
        if (sex != RE::SEX::kMale && sex != RE::SEX::kFemale) { state.physicsAuthority.reject(claw::PhysicsRejection::identity); finish(); return; }
        if (!morphs) { state.physicsAuthority.reject(claw::PhysicsRejection::provider); finish(); return; }
        if (target->GetRace() == beastRace && target->Is3DLoaded() && target->Get3D(false)) {
            const auto actual = sampleTargetModel(target);
            const auto availability = claw::targetModelAvailability(actual.observation);
            if (availability != claw::TargetModelAvailability::ready) {
                if (availability == claw::TargetModelAvailability::missing || availability == claw::TargetModelAvailability::ambiguous)
                    state.physicsAuthority.requireModel(false);
                deferPhysicsTargetModel(target->GetFormID()); finish(); return;
            }
        }
#if defined(CLAW_PHYSICS_MODEL_HEADER)
        const auto& compiled = compiledPhysicsModel(sex == RE::SEX::kFemale);
        if (compiled.identity != model || compiled.morphs != ordered) {
            SKSE::log::warn("CLAW physics host/model identity or ordered morph names differ from compiled fit");
            state.physicsAuthority.reject(claw::PhysicsRejection::model); finish(); return;
        }
#endif
        if (!state.physicsAuthority.commit(ticket, physicsOwner(state), pending->second)) { finish(); return; }
        physicsRegistrationRequests.erase(target);
        auto previous = physicsBindings.find(target->GetFormID());
        if (ticket.admission == claw::PhysicsAdmission::renewal && previous != physicsBindings.end()) {
            auto& binding = previous->second;
            binding.registration = ticket.request; binding.generation = generation;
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
            binding.female = sex == RE::SEX::kFemale;
            physicsBindings.insert_or_assign(target->GetFormID(), std::move(binding));
        }
        observePhysics(target);
    };
    try { tasks->AddTask(std::move(apply)); }
    catch (...) {
        lock.lock();
        const auto pending = physicsRegistrationRequests.find(actor);
        if (pending != physicsRegistrationRequests.end() && pending->second == request) {
            physicsRegistrationRequests.erase(pending);
            if (const auto found = states.find(id); found != states.end()) found->second.physicsAuthority.cancel(*ticket);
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
std::string rotatePhysicsSession(bool authorize, std::string_view expectedSession = {}) {
    std::unique_lock lock(mutex);
    if (!enabled || !physicsSessionRevision || (!authorize && !physicsSessionMatches(expectedSession))) return {};
    physicsSessionAuthorized = authorize;
    if (authorize) physicsSessionWorld = epoch.load(); // Issued world is immutable until another explicit begin.
    physicsSessionRevision = physicsSessionRevision == std::numeric_limits<std::uint64_t>::max() ? 0 : physicsSessionRevision + 1;
    physicsPopulationEnabled = false;
    for (const auto& [pointer, request] : physicsRegistrationRequests) {
        const auto state = states.find(pointer->formID);
        if (state != states.end() && boundTo(state->second, pointer)) state->second.physicsAuthority.suspend();
    }
    physicsRegistrationRequests.clear();
    for (auto& [id, binding] : physicsBindings) {
        const auto state = states.find(id);
        if (state != states.end() && state->second.runtimeSerial == binding.runtime && boundTo(state->second, binding.pointer))
            state->second.physicsAuthority.suspend();
        binding.active = false; binding.ready = false; binding.observation.invalidate();
    }
    auto token = physicsSessionToken();
    lock.unlock();
    queuePinCollection();
    return token;
}
RE::BSFixedString physicsBeginSession(RE::StaticFunctionTag*) {
    return RE::BSFixedString(rotatePhysicsSession(true));
}
RE::BSFixedString physicsEndSession(RE::StaticFunctionTag*, RE::BSFixedString expectedSession) {
    return RE::BSFixedString(rotatePhysicsSession(false, expectedSession.c_str()));
}
RE::BSFixedString physicsSession(RE::StaticFunctionTag*) {
    std::lock_guard lock(mutex); return RE::BSFixedString(physicsSessionToken());
}
bool physicsSetPopulation(RE::StaticFunctionTag*, bool optIn, RE::BSFixedString expectedSession) {
    std::lock_guard lock(mutex);
    if (!physicsSessionMatches(expectedSession.c_str()) || (optIn && !physicsSessionAuthorized)) return false;
    physicsPopulationEnabled = optIn;
    return true; // Never clears per-runtime tombstones.
}

void physicsUnregister(RE::StaticFunctionTag*, RE::Actor* actor, bool retainForCleanup, RE::BSFixedString expectedSession) {
    if (!actor) return;
    std::unique_lock lock(mutex);
    if (!physicsSessionMatches(expectedSession.c_str())) return;
    physicsRegistrationRequests.erase(actor);
    const auto state = states.find(actor->formID);
    if (state != states.end() && boundTo(state->second, actor)) state->second.physicsAuthority.suspend();
    const auto found = physicsBindings.find(actor->formID);
    if (found != physicsBindings.end() && found->second.pointer == actor) {
        if (retainForCleanup) { found->second.active = false; found->second.ready = false; }
        else physicsBindings.erase(found);
    }
    lock.unlock();
    queuePinCollection(); // Sticky cheap authority survives; root release stays on main task.
}

bool physicsActorCurrent(RE::StaticFunctionTag*, RE::Actor* actor) {
    if (!actor || !enabled) return false;
    std::lock_guard lock(mutex);
    const auto found = physicsBindings.find(actor->formID);
    const auto state = states.find(actor->formID);
    return found != physicsBindings.end() && found->second.pointer == actor && found->second.world == epoch &&
        state != states.end() && !state->second.quarantined && boundTo(state->second, actor) &&
        state->second.runtimeSerial == found->second.runtime && state->second.physicsAuthority.cleanupAllowed(physicsOwner(state->second));
}

PhysicsBinding* findPhysicsSnapshot(RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    if (!enabled || !actor || snapshot <= 0) return nullptr;
    const auto found = physicsBindings.find(actor->formID);
    if (found == physicsBindings.end()) return nullptr;
    auto& binding = found->second;
    const auto state = states.find(actor->formID);
    return binding.pointer == actor && binding.world == epoch && binding.ready && binding.generation == generation &&
        binding.snapshot == static_cast<std::uint32_t>(snapshot) && state != states.end() && !state->second.quarantined &&
        boundTo(state->second, actor) && state->second.runtimeSerial == binding.runtime &&
        state->second.physicsAuthority.publishable(physicsOwner(state->second), binding.authorityRevision) ? &binding : nullptr;
}

const PhysicsBinding* physicsSnapshot(RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    const auto* binding = findPhysicsSnapshot(actor, generation, snapshot);
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (binding && !binding->poseOffer.readable()) return nullptr;
#endif
    return binding;
}

bool physicsClaimSnapshot(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    std::lock_guard lock(mutex);
    auto* binding = findPhysicsSnapshot(actor, generation, snapshot);
    if (!binding || binding->delivered) return false;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (binding->poseOffer.captured) {
        const auto now = std::chrono::steady_clock::now();
        if (!binding->poseOffer.claim(now)) return false;
#if defined(CLAW_TRACE_VR_POSE_ACK)
        if (binding->poseReceipt) binding->poseReceipt->claimed = now;
#endif
    }
#endif
    return true;
}

void physicsCancelSnapshot(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation,
        std::int32_t snapshot, bool helperBusy) {
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    if (!actor || snapshot <= 0) return;
    std::lock_guard lock(mutex);
    const auto found = physicsBindings.find(actor->formID);
    if (found == physicsBindings.end()) return;
    auto& binding = found->second;
    // Release the exact claim even if the actor's lifecycle made it unreadable.
    if (binding.pointer != actor || binding.world != epoch || binding.generation != generation ||
        binding.snapshot != static_cast<std::uint32_t>(snapshot) || !binding.poseOffer.claimed) return;
    if (helperBusy && binding.ready) binding.poseOffer.claimed = false;
    else discardPhysicsPoseOffer(binding, false);
#else
    (void)actor; (void)generation; (void)snapshot; (void)helperBusy;
#endif
}

bool physicsConditionCurrent(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString condition, RE::BSFixedString expectedSession) {
    if (!actor) return false;
    std::lock_guard lock(mutex);
    const auto found = physicsBindings.find(actor->formID);
    const auto state = states.find(actor->formID);
    if (!physicsSessionMatches(expectedSession.c_str()) || found == physicsBindings.end() || state == states.end() ||
        !found->second.active || found->second.pointer != actor || found->second.world != epoch ||
        state->second.quarantined || !boundTo(state->second, actor) || state->second.runtimeSerial != found->second.runtime) return false;
    const auto& authority = state->second.physicsAuthority;
    if (authority.pending()) return false;
    const std::string_view kind{condition.c_str()};
    if (kind == "renew") return found->second.condition == "waiting" && authority.renewable(physicsOwner(state->second));
    if (kind == "ready") return found->second.condition == "waiting" && authority.renewable(physicsOwner(state->second));
    return found->second.condition == kind && (authority.rejected() ||
        ((kind == "human" || kind == "unloaded") && authority.renewable(physicsOwner(state->second))));
}

bool physicsSnapshotCurrent(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    std::lock_guard lock(mutex); return physicsSnapshot(actor, generation, snapshot) != nullptr;
}
bool physicsRefitPending(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t previousSnapshot) {
    if (!actor || !enabled || previousSnapshot < 0) return false;
    std::lock_guard lock(mutex);
    const auto found = physicsBindings.find(actor->formID);
    const auto state = states.find(actor->formID);
    return state != states.end() && state->second.physicsAuthority.publishable(physicsOwner(state->second), found == physicsBindings.end() ? 0 : found->second.authorityRevision) &&
        found != physicsBindings.end() && found->second.pointer == actor && found->second.world == epoch &&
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
    out << "],\"bones\":[";
    for (std::size_t i = 0; i < support.bones.size(); ++i) {
        if (i) out << ',';
        out << "{\"name\":" << claw::jsonString(support.bones[i]) << ",\"world\":";
        writePoseArray(out, receipt.pose.world[i]);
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
        std::lock_guard lock(mutex);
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
    std::lock_guard lock(mutex);
    const auto found = physicsBindings.find(actor->formID);
    if (found != physicsBindings.end() && found->second.pointer == actor && found->second.world == epoch &&
        found->second.condition == condition.c_str()) found->second.delivered = true;
}
std::vector<float> physicsValues(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    std::lock_guard lock(mutex);
    const auto* binding = physicsSnapshot(actor, generation, snapshot);
    return binding ? binding->observation.published : std::vector<float>{};
}
float physicsWeight(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot) {
    std::lock_guard lock(mutex);
    const auto* binding = physicsSnapshot(actor, generation, snapshot);
    return binding ? binding->observation.publishedWeight : -1.0F;
}
std::vector<std::int32_t> physicsPoseChangedSlots(RE::StaticFunctionTag*, RE::Actor* actor,
        std::int32_t generation, std::int32_t snapshot, std::int32_t previousSnapshot) {
    if (previousSnapshot <= 0) return {};
    std::lock_guard lock(mutex);
    const auto* binding = physicsSnapshot(actor, generation, snapshot);
    if (!binding || binding->poseBaseSnapshot != static_cast<std::uint32_t>(previousSnapshot)) return {};
    return binding->poseChangedSlots;
}
std::vector<float> physicsCapsule(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t generation, std::int32_t snapshot, std::int32_t slot) {
    std::lock_guard lock(mutex);
    const auto* binding = physicsSnapshot(actor, generation, snapshot);
#if defined(CLAW_PHYSICS_MODEL_HEADER)
    if (!binding || slot < 0) return {};
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    const auto& capsules = binding->poseOffer.captured ? binding->offeredCapsules : binding->capsules;
#else
    const auto& capsules = binding->capsules;
#endif
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
    const auto route = binding->poseRoute.value_or(claw::PhysicsContactRoute::stock);
#else
    const auto route = claw::PhysicsContactRoute::stock;
#endif
    const auto& compiled = compiledPhysicsModel(binding->female, route);
    const auto index = static_cast<std::size_t>(slot);
    if (index >= capsules.size() || index >= compiled.slots.size() || !compiled.slots[index].active) return {};
    const auto geometry = capsuleGeometry(capsules[index]);
    return {geometry.begin(), geometry.end()};
#else
    (void)binding; (void)slot;
#endif
    return {};
}
RE::BSFixedString physicsModel(RE::StaticFunctionTag*) {
#if defined(CLAW_PHYSICS_MODEL_HEADER)
    return RE::BSFixedString(compiledPhysicsModel(false).identity);
#else
    return {};
#endif
}

bool registerPapyrus(RE::BSScript::IVirtualMachine* vm) {
    constexpr auto script = "CLAWDistributionNative";
    vm->RegisterFunction("GetPresetNames", script, presetNames);
    vm->RegisterFunction("HasHumanTrait", script, hasHumanTrait);
    vm->RegisterFunction("GetHumanTrait", script, humanTrait);
    vm->RegisterFunction("GetAppearanceStatus", script, appearanceStatus);
    vm->RegisterFunction("GetCoatPatterns", script, coatPatterns);
    vm->RegisterFunction("SetCoatPattern", script, setCoatPattern);
    vm->RegisterFunction("ClearCoatPattern", script, clearCoatPattern);
    vm->RegisterFunction("GetCoatPattern", script, coatPattern);
    vm->RegisterFunction("GetAppliedCoatPattern", script, appliedCoatPattern);
    vm->RegisterFunction("GetCoatPatternStatus", script, coatPatternStatus);
    vm->RegisterFunction("RequestCoatSurfaceAudit", script, requestCoatSurfaceAudit);
    vm->RegisterFunction("GetCoatSurfaceAudit", script, coatSurfaceAudit);
    vm->RegisterFunction("GetCoatSurfaceAuditChunks", script, coatSurfaceAuditChunks);
    vm->RegisterFunction("AssignPreset", script, assignPreset);
    vm->RegisterFunction("GetAssigned", script, assigned);
    vm->RegisterFunction("GetMorphFamily", script, morphFamily);
    vm->RegisterFunction("GetStatus", script, getStatus);
    vm->RegisterFunction("GetLastError", script, lastError);
    vm->RegisterFunction("GetOwnMorph", script, ownMorph);
    vm->RegisterFunction("GetHumanWeight", script, humanWeight);
    vm->RegisterFunction("GetBeastWeight", script, beastWeight);
    vm->RegisterFunction("ClearOwn", script, clearRequest);
    vm->RegisterFunction("Refresh", script, refreshRequest);
    vm->RegisterFunction("ConfigureMorphLink", script, configureMorphLink);
    vm->RegisterFunction("DisableMorphLink", script, disableMorphLink);
    vm->RegisterFunction("ConfigureMorphFamily", script, configureMorphFamily);
    vm->RegisterFunction("GetMorphFamilies", script, morphFamilies);
    vm->RegisterFunction("EnableOBodySourcePopulation", script, enableOBodySourcePopulation);
    vm->RegisterFunction("GetOBodySourceStatus", script, oBodySourceStatus);
    vm->RegisterFunction("RequestSourceBootstrap", script, requestSourceBootstrap);
    vm->RegisterFunction("ClaimSourceBootstrap", script, claimSourceBootstrap);
    vm->RegisterFunction("RegisterActor", "CLAWPhysicsNative", physicsRegister);
    vm->RegisterFunction("RegisterQualifiedActor", "CLAWPhysicsNative", physicsRegisterQualified);
    vm->RegisterFunction("RegisterInitialActor", "CLAWPhysicsNative", physicsRegisterInitial);
    vm->RegisterFunction("GetSessionToken", "CLAWPhysicsNative", physicsSession);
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
    return true;
}

void exchange() {
    InterfaceExchangeMessage message;
    SKSE::GetMessagingInterface()->Dispatch(InterfaceExchangeMessage::kMessage_ExchangeInterface,
        &message, sizeof(message), "skee");
    if (message.interfaceMap) {
        auto* interface = message.interfaceMap->QueryInterface("BodyMorph");
        // All used methods belong to the stable v4 prefix. The v5-only trailing
        // callback is not called. An older interface cannot qualify this ABI.
        if (interface && interface->GetVersion() >= IBodyMorphInterface::kPluginVersion4)
            morphs = static_cast<IBodyMorphInterface*>(interface);
        auto* overrides = message.interfaceMap->QueryInterface("Override");
        if (overrides && overrides->GetVersion() >= IOverrideInterface::kPluginVersion2)
            appearanceOverrides = static_cast<IOverrideInterface*>(overrides);
    }
    SKSE::log::info("SKEE body morph API {}", morphs ? "available" : "unavailable");
    SKSE::log::info("SKEE appearance Override API {}", appearanceOverrides ? "available" : "unavailable");
}

void exchangeOBodyReadiness() {
    obodyApiReady = false;
#if defined(CLAW_OBODY_API_HEADER)
    OBody::API::SKSEMessages::RequestPluginInterface request{};
    request.version = OBody::API::PluginAPIVersion::v1;
    request.pluginInterface = &obodyAPI;
    request.readinessEventListener = &obodyReadiness;
    SKSE::GetMessagingInterface()->Dispatch(decltype(request)::type, &request, sizeof(request), "OBody");
    obodyApiAvailable = obodyAPI != nullptr;
    SKSE::log::info("OBody public readiness interface {}", obodyAPI ? "available" : "unavailable");
#else
    SKSE::log::info("OBody source bootstrap unavailable: optional public API SDK was not selected at build time");
#endif
}

std::filesystem::path dataDirectory() {
    std::array<wchar_t, 32768> executable{};
    const auto length = GetModuleFileNameW(nullptr, executable.data(), static_cast<std::uint32_t>(executable.size()));
    if (!length || length >= executable.size()) throw std::runtime_error("cannot locate game executable directory");
    return std::filesystem::path(std::wstring(executable.data(), length)).parent_path() / "Data";
}
std::filesystem::path presetDirectory() { return dataDirectory() / claw::presetRelativePath; }

void notifyLoaded(std::uint64_t token) {
    if (!tasks) return;
    tasks->AddTask([token] {
        if (!enabled || token != epoch) return;
        if (auto* source = SKSE::GetModCallbackEventSource()) {
            SKSE::ModCallbackEvent event;
            event.eventName = "CLAWDistribution_Loaded";
            event.strArg = "0.1.0";
            event.numArg = 1;
            event.sender = nullptr;
            source->SendEvent(&event);
        }
    });
}

void message(SKSE::MessagingInterface::Message* event) {
    if (!event) return;
    using Type = SKSE::MessagingInterface;
    // Disarm before logging or other potentially blocking work, including when
    // a notification arrives before DataLoaded/menu registration.
    if (event->type == Type::kPreLoadGame) disarmInitialWorld(claw::InitialWorldDisarm::preLoad, true);
    else if (event->type == Type::kNewGame) disarmInitialWorld(claw::InitialWorldDisarm::authoritativeWorld, true);
    else if (event->type == Type::kPostLoadGame) {
        const bool success = claw::mayActivateWorld(claw::WorldStart::postLoadGame, event->dataLen, reinterpret_cast<std::uintptr_t>(event->data));
        disarmInitialWorld(success ? claw::InitialWorldDisarm::authoritativeWorld : claw::InitialWorldDisarm::refusedPostLoad, !success);
    }
    SKSE::log::info("CLAW lifecycle SKSE message={} length={} value={:X} epoch={} enabled={}",
        event->type, event->dataLen, reinterpret_cast<std::uintptr_t>(event->data), epoch.load(), enabled.load());
    switch (event->type) {
    case Type::kPostPostLoad: exchange(); exchangeOBodyReadiness(); break;
    case Type::kPreLoadGame:
        {
            std::lock_guard lock(mutex);
            requestChannels.clear(); // Pool keeps pins until main-task collection.
            physicsBindings.clear(); physicsRegistrationRequests.clear();
            physicsSessionAuthorized = false; physicsPopulationEnabled = false; physicsPopulationBlocked.clear();
            obodySourcePopulationEnabled = false;
        }
        queuePinCollection();
        break;
    case Type::kDataLoaded:
        {
            std::lock_guard lock(mutex);
            try { catalog.loadDirectory(presetDirectory()); }
            catch (const std::exception& error) { catalog.clear(); SKSE::log::error("CLAW preset path: {}", error.what()); }
            for (const auto& error : catalog.diagnostics()) SKSE::log::error("{}: {}", error.source, error.reason);
            SKSE::log::info("CLAW catalog contains {} presets", catalog.size());
            try { morphProfiles.loadFile(dataDirectory() / claw::morphProfilesRelativePath); }
            catch (const std::exception& error) { SKSE::log::error("CLAW morph family catalog: {}", error.what()); }
            if (!morphProfiles.valid()) SKSE::log::warn("CLAW morph family catalog: {}", morphProfiles.error());
            bodyBindingWarnings.clear();
            try { bodyFamilyBindings.loadFile(dataDirectory() / claw::bodyFamilyBindingsRelativePath, morphProfiles); }
            catch (const std::exception& error) { SKSE::log::error("CLAW body family bindings: {}", error.what()); }
            if (!bodyFamilyBindings.error().empty()) SKSE::log::error("CLAW body family bindings: {}", bodyFamilyBindings.error());
            const auto dataRoot = dataDirectory();
            auto& appearance = claw::appearance::runtime;
            coatMatrix.reset();
            try {
                const auto readXml = [&](const std::filesystem::path& relative, std::uintmax_t limit = 65536) {
                    const auto path = dataRoot / relative;
                    const auto size = std::filesystem::file_size(path);
                    if (!size || size > limit) throw std::runtime_error("Invalid coat configuration size");
                    std::ifstream stream(path, std::ios::binary);
                    std::string text(static_cast<std::size_t>(size), '\\0');
                    if (!stream.read(text.data(), static_cast<std::streamsize>(size)) ||
                        stream.peek() != std::char_traits<char>::eof())
                        throw std::runtime_error("Coat configuration read/size mismatch");
                    return text;
                };
                auto matrix = claw::appearance::CoatMatrix::parse(readXml(claw::appearance::coatMatrixRelativePath));
                auto mapping = claw::appearance::CoatMapping::parse(readXml(claw::appearance::coatMappingRelativePath));
                mapping.checkOutputs(matrix.evaluate({}, 0));
                claw::appearance::CoatLibrary materials;
                if (mapping.usesExternalMaterials())
                    materials = claw::appearance::CoatLibrary::parse(readXml(claw::appearance::coatLibraryRelativePath, 131072));
                appearance.setLibrary(std::move(materials), dataRoot);
                appearance.setCoatMapping(std::move(mapping));
                coatMatrix = std::move(matrix);
                SKSE::log::info("CLAW coat matrix and configured material mapping loaded");
            } catch (const std::exception& error) {
                appearance.unavailableCoatMapping(error.what());
                SKSE::log::warn("CLAW coat adapter unavailable: {}", error.what());
            }
        }
        if (auto* source = RE::ScriptEventSourceHolder::GetSingleton()) {
            source->AddEventSink<RE::TESObjectLoadedEvent>(&events);
            source->AddEventSink<RE::TESSwitchRaceCompleteEvent>(&events);
#if defined(CLAW_PHYSICS_EQUIPPED_VR_SUPPORT)
            if (vrRuntime) source->AddEventSink<RE::TESEquipEvent>(&events);
#endif
        }
        if (auto* source = SKSE::GetNiNodeUpdateEventSource()) source->AddEventSink(&events);
        if (auto* source = SKSE::GetModCallbackEventSource()) source->AddEventSink(&events);
        if (vrRuntime) {
            if (auto* ui = RE::UI::GetSingleton()) ui->AddEventSink<RE::MenuOpenCloseEvent>(&events);
            else SKSE::log::warn("CLAW initial VR world menu observation unavailable: UI missing at data-loaded");
            std::lock_guard lock(initialWorldMutex);
            SKSE::log::info("CLAW initial VR world fallback at data-loaded: stage={} disarm={}",
                claw::initialWorldName(initialWorld.stage()), claw::initialWorldName(initialWorld.disarmReason()));
        }
#if defined(CLAW_PHYSICS_MODEL_HEADER)
        startPhysicsWorker();
#endif
        timer = std::jthread([](std::stop_token stop) {
            if (vrRuntime) {
                using Clock = std::chrono::steady_clock;
                auto nextScan = Clock::now() + std::chrono::seconds(2);
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
                auto nextPose = Clock::now() + claw::physics::vrPosePeriod;
#endif
                while (!stop.stop_requested()) {
                    auto wake = nextScan;
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
                    wake = std::min(wake,nextPose);
#endif
                    // Bound the first tick after a new player rig, even during an ordinary idle scan.
                    std::this_thread::sleep_until(std::min(wake,Clock::now()+std::chrono::milliseconds(rigActive ? 16 : 200)));
                    if (stop.stop_requested()) return;
                    const auto now = Clock::now();
                    queueRigTick();
#if defined(CLAW_PHYSICS_POSED_VR_SUPPORT)
                    if (now >= nextPose) { nextPose = now + claw::physics::vrPosePeriod; queuePhysicsPoseScan(); }
#endif
                    if (now >= nextScan) { nextScan = now + std::chrono::seconds(2); queueScan(); }
                }
                return;
            }
            while (!stop.stop_requested()) { std::this_thread::sleep_for(std::chrono::seconds(2)); if (!stop.stop_requested()) queueScan(); }
        });
        break;
    case Type::kNewGame:
        {
            std::lock_guard lock(mutex);
            resetNewGameSession();
        }
        [[fallthrough]];
    case Type::kPostLoadGame:
        if (!claw::mayActivateWorld(event->type == Type::kNewGame ? claw::WorldStart::newGame : claw::WorldStart::postLoadGame,
            event->dataLen, reinterpret_cast<std::uintptr_t>(event->data))) {
            // Retain state for safe later recovery, but admit no work or Loaded
            // notification after a failed/malformed load-completion message.
            SKSE::log::warn("CLAW world activation refused: saved game did not load successfully");
            queuePinCollection();
            break;
        }
        {
            std::uint64_t activeEpoch{};
            {
                std::lock_guard lock(mutex);
                enabled = true; activeEpoch = ++epoch;
            }
            SKSE::log::info("CLAW authoritative world activated: message={} epoch={}", event->type, activeEpoch);
            queueScan(); notifyLoaded(activeEpoch);
        }
        break;
    default: break;
    }
}
}

extern "C" __declspec(dllexport) constinit SKSE::PluginVersionData SKSEPlugin_Version = [] {
    SKSE::PluginVersionData version;
    version.PluginVersion({0, 14, 0, 0});
    version.PluginName("CLAWDistribution");
    version.AuthorName("CLAW contributors");
    version.versionIndependenceEx = SKSE::PluginVersionData::kVersionIndependentEx_AddressLibraryV5;
    for (std::size_t index = 0; index < claw::runtimeTargets.size(); ++index)
        version.compatibleVersions[index] = claw::runtimeTargets[index].game.pack();
    // CommonLib selects both pre/post629 struct layouts. As in CommonLib's
    // StructCompatibility::Independent declaration, this bit means no fixed
    // incompatible layout assumption. SKSE minima differ by runtime below.
    version.versionIndependenceEx |= SKSE::PluginVersionData::kVersionIndependentEx_NoStructUse;
    version.MinimumRequiredXSEVersion({0, 0, 0, 0});
    return version;
}();

extern "C" __declspec(dllexport) bool SKSEPlugin_Query(const SKSE::QueryInterface* skse, SKSE::PluginInfo* info) {
    if (!info) return false;
    info->infoVersion = SKSE::PluginInfo::kVersion; info->name = "CLAWDistribution"; info->version = 1;
    return runtimeTarget(skse) != nullptr;
}

extern "C" __declspec(dllexport) bool SKSEPlugin_Load(const SKSE::LoadInterface* skse) {
    const auto* target = runtimeTarget(skse);
    if (!target) return false;
    try {
        const auto directory = SKSE::log::log_directory();
        if (directory) {
            auto logger = std::make_shared<spdlog::logger>("CLAWDistribution",
                std::make_shared<spdlog::sinks::basic_file_sink_mt>((*directory / "CLAWDistribution.log").string(), true));
            spdlog::set_default_logger(std::move(logger)); spdlog::set_level(spdlog::level::info); spdlog::flush_on(spdlog::level::warn);
        }
        SKSE::Init(skse, {.log = false}); // Keep this plugin's existing logger.
        if (REL::Module::get().version() != target->game ||
            REL::Module::IsVR() != (target->family == claw::RuntimeFamily::vr) ||
            REL::Module::IsAE() != (target->family == claw::RuntimeFamily::ae) ||
            REL::Module::IsSE() != (target->family == claw::RuntimeFamily::se)) return false;
        SKSE::log::info("Universal CommonLib candidate runtime {} / SKSE {:08X}; engine qualification is separate", target->game.string(), skse->SKSEVersion());
        vrRuntime = target->family == claw::RuntimeFamily::vr;
        tasks = SKSE::GetTaskInterface();
        const auto* serial = SKSE::GetSerializationInterface();
        if (!tasks || !serial || !SKSE::GetPapyrusInterface() || !SKSE::GetMessagingInterface()) return false;
        serial->SetUniqueID(serializationID); serial->SetSaveCallback(save); serial->SetLoadCallback(load); serial->SetRevertCallback(revert);
        serial->SetFormDeleteCallback(deleted);
        return SKSE::GetPapyrusInterface()->Register(registerPapyrus) && SKSE::GetMessagingInterface()->RegisterListener(message);
    } catch (const std::exception&) { return false; }
}
