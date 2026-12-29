#include "ActorRuntime.h"
#include "Runtime.h"
#include "claw/Appearance.h"
#include <limits>
#include <random>
#include <utility>

namespace claw::runtime {

// Scene references have process lifetime. A DLL detach may follow engine
// teardown and is never a safe place to drop the last intrusive reference.
ActorRuntime::ActorRuntime()
    : pins(*new std::map<RE::Actor*, Pin>()), coats(*new claw::appearance::Runtime) {}

namespace {
ActorRuntime registry;
}
ActorRuntime& actors() noexcept { return registry; }

std::uint64_t newNamespace() {
    std::random_device random;
    const auto value = (static_cast<std::uint64_t>(random()) << 32) | random();
    return value ? value : 1;
}

void logError(State& state, std::string reason, Status status) {
    if (state.error != reason) SKSE::log::warn("CLAW Distribution: {}", reason);
    state.error = std::move(reason);
    state.status = status;
}

void revokeSourceBootstrap(State& state) {
    state.sourceRevoked = true; state.sourceReady = false;
    state.sourceValidationPending = false; state.sourceToken = 0;
}

// One intrusive pin per physical Actor, shared by pending tasks/requests/natives.
// Native callbacks never remove entries: a task can finish before its callback
// returns, so use_count alone is safe only when THIS pool keeps the last pin.
Pin ActorRuntime::pinActor(RE::Actor* actor) {
    if (!actor) return {};
    if (const auto found = pins.find(actor); found != pins.end()) return found->second;
    if (pins.size() >= maxActors || nextPinSerial == std::numeric_limits<std::uint64_t>::max()) return {};
    auto pin = std::make_shared<ActorPin>(actor, nextPinSerial++);
    pins.emplace(actor, pin);
    return pin;
}

// Called only in SKSE tasks. State owns no intrusive Actor pin. The pool protects
// pending/native owners until their final main-safe collection.
void ActorRuntime::collectActorPins() {
    claw::collectUnshared(pins);
}

std::optional<claw::RequestToken> ActorRequestChannel::begin(RE::FormID id, const Pin& owner) const {
    return ledger.begin(id, currentWorld().epoch.load(), owner->serial, owner);
}
bool ActorRequestChannel::owns(RE::FormID id, claw::RequestToken ticket) const {
    return ledger.owns(id, ticket, currentWorld().epoch.load());
}
void ActorRequestChannel::finish(RE::FormID id, claw::RequestToken ticket, std::string error) const {
    ledger.finish(id, ticket, currentWorld().epoch.load(), std::move(error));
}
const claw::RequestLedger<Pin>::Request* ActorRequestChannel::find(RE::Actor* actor, const State* state) const {
    if (!actor) return nullptr;
    const auto pin = pins.find(actor);
    const auto* bound = state && !state->quarantined ? &(state->*latest) : nullptr;
    return ledger.resolve(actor->formID, currentWorld().epoch.load(), pin == pins.end() ? 0 : pin->second->serial,
                          bound, state ? state->runtimeSerial : 0);
}

bool currentOwner(RE::Actor* actor) {
    return actor && !actor->IsDeleted() && RE::TESForm::LookupByID<RE::Actor>(actor->GetFormID()) == actor;
}
bool boundTo(const State& state, const RE::Actor* actor) {
    return state.runtimeSerial && state.runtimePointer == actor;
}
std::optional<claw::Sex> npcSex(const RE::TESNPC* base) {
    if (!base) return std::nullopt;
    switch (base->GetSex()) {
    case RE::SEX::kMale: return claw::Sex::male;
    case RE::SEX::kFemale: return claw::Sex::female;
    default: return std::nullopt;
    }
}

State* ActorRuntime::find(RE::FormID id) {
    const auto entry = states.find(id);
    return entry == states.end() ? nullptr : &entry->second;
}
State* ActorRuntime::boundState(const RE::Actor* actor) {
    auto* state = actor ? find(actor->formID) : nullptr;
    return state && boundTo(*state, actor) ? state : nullptr;
}
const State* ActorRuntime::readableState(const RE::Actor* actor) {
    const auto* state = boundState(actor);
    return state && !state->quarantined ? state : nullptr;
}

void ActorRuntime::quarantine(ActorStates::iterator entry, std::string error) {
    auto& [id, state] = *entry;
    coats.forget(id);
    revokeSourceBootstrap(state);
    state.quarantined = true; state.runtimeSerial = 0; state.runtimePointer = nullptr;
    state.runtimeHandle.reset(); state.cache.clear();
    state.physicsAuthority.reject(claw::PhysicsRejection::identity);
    state.vrBody.reset();
    logError(state, std::move(error));
}
void ActorRuntime::quarantineOnTask(ActorStates::iterator entry, std::string error) {
    quarantine(entry, std::move(error));
    collectPins();
}
ActorRuntime::ActorStates::iterator ActorRuntime::eraseActor(ActorStates::iterator entry, std::uint64_t requestOwner) {
    const auto& [id, state] = *entry;
    if (requestOwner) requestChannels.eraseOwner(id, requestOwner);
    requestChannels.eraseOwner(id, state.latestRequest.token.owner);
    requestChannels.eraseOwner(id, state.latestCoatRequest.token.owner);
    coats.forget(id);
    return states.erase(entry);
}
void ActorRuntime::checkRuntimeInstances() {
    for (auto it = states.begin(); it != states.end();) {
        auto& state = it->second;
        if (!state.runtimeSerial || state.quarantined) { ++it; continue; }
        const auto actor = std::as_const(state.runtimeHandle).get(); // Const resolution; strong temporary lives only in this main task.
        if (!claw::sameRuntimeActor(state.runtimePointer, actor.get(), state.runtimePointer)) {
            quarantineOnTask(it, "runtime actor handle expired or changed; saved assignment quarantined");
        } else if (actor->IsDeleted()) {
            const auto pin = pins.find(actor.get());
            it = eraseActor(it, pin == pins.end() ? 0 : pin->second->serial);
            continue;
        } else if (RE::TESForm::LookupByID<RE::Actor>(it->first) != actor.get()) {
            quarantineOnTask(it, "runtime actor no longer owns saved FormID; assignment quarantined");
        } else if (!actor->Is3DLoaded() || !actor->Get3D()) {
            coats.restore(actor.get());
            state.status = Status::unloaded; state.dirty = true;
            if (state.defaultRoot) revokeSourceBootstrap(state);
        }
        ++it;
    }
}

void ActorRuntime::resolveBeastRace() {
    if (beastRace_) return;
    if (auto* data = RE::TESDataHandler::GetSingleton())
        beastRace_ = data->LookupForm<RE::TESRace>(0xCDD84, "Skyrim.esm");
}

TargetModelSample sampleTargetModel(RE::Actor* actor) {
    // Main-task only. Required geometries stay pinned through application and
    // the final comparison, including replacement beneath an unchanged root.
    TargetModelSample sample;
    sample.root.reset(actor->Is3DLoaded() ? actor->Get3D(false) : nullptr);
#if defined(CLAW_TRACE_VR_POSE_ACK)
    std::size_t decals{};
#endif
    std::array<RE::BSFixedString, claw::targetModelRoles.size()> names;
    for (std::size_t i = 0; i < names.size(); ++i) names[i] = RE::BSFixedString{claw::targetModelRoles[i].data()};
    sample.observation = claw::collectTargetModel(sample.root.get(), [&](RE::NiAVObject* object) {
        auto* geometry = claw::actorModelGeometry(object);
#if defined(CLAW_TRACE_VR_POSE_ACK)
        if (!geometry && object->AsGeometry()) ++decals;
#endif
        claw::TargetModelObject actual{geometry != nullptr};
        for (std::size_t i = 0; i < names.size(); ++i) if (object->name == names[i]) {
            actual.role = i;
            if (geometry && !sample.roles[i]) sample.roles[i].reset(geometry);
            break;
        }
        return actual;
    }, claw::visitModelChildren);
#if defined(CLAW_TRACE_VR_POSE_ACK)
    if (decals) SKSE::log::info("CLAW model actor={:08X} shapes={} decals={} ready={}",
        actor->GetFormID(), sample.observation.geometries, decals,
        claw::targetModelAvailability(sample.observation) == claw::TargetModelAvailability::ready);
#endif
    return sample;
}

void ActorRuntime::bindRuntime(State& state, RE::Actor* actor, const RE::ActorHandle& handle) {
    state.runtimeHandle = handle;
    state.runtimePointer = actor;
    state.runtimeSerial = nextRuntimeSerial++;
    state.physicsAuthority = claw::PhysicsAuthority{{currentWorld().epoch.load(), state.runtimeSerial}};
}

State* ActorRuntime::stateFor(RE::Actor* actor, bool create, Initializer initialize) {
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
            quarantineOnTask(found, "actor VM deletion identity unavailable or changed; assignment quarantined");
            return &state;
        }
        if (state.runtimeSerial) {
            const auto witness = std::as_const(state.runtimeHandle).get();
            if (!claw::sameRuntimeActor(state.runtimePointer, witness.get(), actor))
                quarantineOnTask(found, "actor runtime identity conflicts with saved FormID; assignment quarantined");
            return &state;
        }
        if (nextRuntimeSerial == std::numeric_limits<std::uint64_t>::max()) return nullptr;
        const auto runtime = actor->GetHandle();
        const auto witness = runtime.get();
        if (!witness || witness.get() != actor) {
            quarantineOnTask(found, "restored runtime actor handle unavailable; assignment quarantined");
            return &state;
        }
        bindRuntime(state, actor, runtime);
        return &state;
    }
    if (!create || !handle || states.size() >= maxActors || nextIdentity == std::numeric_limits<std::uint64_t>::max() ||
        nextRuntimeSerial == std::numeric_limits<std::uint64_t>::max()) return nullptr;
    const auto runtime = actor->GetHandle();
    const auto witness = runtime.get();
    if (!witness || witness.get() != actor) return nullptr;
    if (!namespaceID) namespaceID = newNamespace();
    State state;
    const auto newSex = npcSex(actor->GetActorBase());
    if (!newSex) return nullptr;
    state.sex = *newSex;
    if (initialize && !initialize(actor, id, state)) return nullptr;
    state.identity = nextIdentity++;
    state.vmHandle = handle;
    bindRuntime(state, actor, runtime);
    return &states.emplace(id, std::move(state)).first->second;
}

void ActorRuntime::revokeAdvertisedSources() {
    for (auto& [id, state] : states) {
        (void)id;
        if (state.sourceAdvertised) revokeSourceBootstrap(state);
    }
}

void ActorRuntime::reset(SessionReset reason) {
    if (reason == SessionReset::serialization) coats.reset();
    if (reason != SessionReset::preLoad) states.clear();
    requestChannels.clear(); // Pins stay in the pool until main-task collection.
    if (reason != SessionReset::preLoad) {
        namespaceID = reason == SessionReset::newGame ? newNamespace() : 0;
        nextIdentity = 1;
    }
}

void ActorRuntime::deleted(RE::VMHandle handle) {
    if (!handle || !currentWorld().tasks) return;
    struct Receipt { RE::FormID id; std::uint64_t identity, runtime, requestOwner; RE::ActorHandle witness; RE::Actor* pointer; };
    std::vector<Receipt> receipts;
    bool quarantined = false;
    {
        std::lock_guard lock(mutex);
        for (auto it = states.begin(); it != states.end(); ++it) {
            auto& [id, state] = *it;
            if (state.vmHandle != handle) continue;
            if (!state.runtimeSerial) {
                quarantine(it, "deletion receipt for unbound saved identity; assignment quarantined");
                quarantined = true;
            } else {
                const auto pin = pins.find(state.runtimePointer);
                receipts.push_back({id, state.identity, state.runtimeSerial,
                    pin == pins.end() ? 0 : pin->second->serial, state.runtimeHandle, state.runtimePointer});
            }
        }
    }
    const auto token = currentWorld().epoch.load();
    for (const auto& receipt : receipts) currentWorld().tasks->AddTask([this, receipt, token] {
        if (token != currentWorld().epoch) return;
        std::lock_guard lock(mutex);
        const auto found = states.find(receipt.id);
        if (found == states.end() || found->second.identity != receipt.identity ||
            found->second.runtimeSerial != receipt.runtime || found->second.runtimePointer != receipt.pointer) return;
        const auto actor = receipt.witness.get();
        // VM handle format/order is not assumed unique across reuse. A late old
        // receipt cannot retire a live current actor just sharing that VM handle.
        if (actor && actor.get() != receipt.pointer) {
            quarantineOnTask(found, "deletion runtime witness changed; saved assignment quarantined"); return;
        }
        if (actor && !actor->IsDeleted() && RE::TESForm::LookupByID<RE::Actor>(receipt.id) == actor.get()) return;
        eraseActor(found, receipt.requestOwner);
    });
    if (quarantined || !receipts.empty()) queuePinCollection();
}

} // namespace claw::runtime
