#include "ActorRuntime.h"
#include "MorphRuntime.h"
#include "PhysicsRuntime.h"
#include "Runtime.h"
#include "claw/Appearance.h"
#include "claw/MorphProfiles.h"
#include "claw/Preset.h"
#include <exception>
#include <string_view>
#include <utility>
#include <vector>

namespace claw::runtime {

namespace {
enum class Operation { assign, clear, refresh, configureMorphLink, disableMorphLink };
struct BodyRequest {
    static const ActorRequestChannel& channel() { return actors().bodyRequests; }
    Operation operation;
    std::string presetName;
    claw::MorphLink link;
    std::optional<claw::Sex> requiredSex;

    bool valid() const {
        return operation != Operation::assign || presets().find(presetName);
    }
    void bind(State& state, claw::RequestToken ticket) const {
        if (operation != Operation::refresh) {
            revokeSourceBootstrap(state);
            state.adoptedDefault = false;
        }
        channel().bind(state, ticket);
    }
    void admit(State& state, claw::RequestToken ticket) const {
        bind(state, ticket);
        state.status = Status::pending;
    }
    std::string apply(RE::Actor* target, claw::RequestToken ticket) {
        auto* state = actors().stateFor(target, true, nullptr); // Manual intent never adopts a population default.
        if (!state) return "actor identity unavailable or reference/pin state limit reached";
        if (state->quarantined || !boundTo(*state, target)) return "actor assignment identity is quarantined";
        bind(*state, ticket); // A queued scan may have adopted a default since admission.
        if (operation == Operation::assign) {
            const auto sex = target->GetActorBase()->GetSex() == RE::SEX::kFemale ? claw::Sex::female : claw::Sex::male;
            if (!actors().beastRace() || target->GetRace() != actors().beastRace()) return "AssignPreset requires the current WerewolfBeastRace";
            if (!presets().find(presetName, sex)) return "preset family does not match actor sex";
            state->preset = std::move(presetName); state->sex = sex; state->suppressed = false; state->link = {};
        } else if (operation == Operation::configureMorphLink) {
            const auto actorSex = npcSex(target->GetActorBase());
            if (!actorSex) return "actor has no readable NPC sex";
            const auto sex = *actorSex;
            if (requiredSex && *requiredSex != sex) return "morph family does not match the actor's readable NPC sex";
            std::string reason;
            if (!link.canonicalize(sex, &reason)) return "invalid morph-to-morph profile: " + reason;
            if (!morphProviderAvailable()) return "SKEE BodyMorph API is unavailable; previous link retained";
            // captureSources stages the traits and commits only after successful capture.
            try { captureSources(target, link, sex, state->humanTraits); }
            catch (const std::exception& error) { return error.what(); }
            state->link = std::move(link); state->sex = sex; state->suppressed = false;
        } else if (operation == Operation::disableMorphLink) state->link = {};
        else if (operation == Operation::clear) state->suppressed = true;
        state->dirty = true;
        refreshActor(target, true);
        return {};
    }
};

struct CoatRequest {
    static const ActorRequestChannel& channel() { return actors().coatRequests; }
    std::optional<std::string> choice;

    bool valid() const { return !choice || actors().coats.knowsPattern(*choice); }
    void admit(State& state, claw::RequestToken ticket) const { channel().bind(state, ticket); }
    std::string apply(RE::Actor* target, claw::RequestToken ticket) const {
        auto* state = actors().stateFor(target, true, adoptDefaults); // Preserve the ordinary automatic body-default path.
        if (!state || state->quarantined || !boundTo(*state, target)) return "coat actor identity unavailable or quarantined";
        channel().bind(*state, ticket);
        if (choice) {
            if (!actors().coats.setPattern(target, *choice)) return "coat selection unavailable or identity limit reached";
        } else actors().coats.clearPattern(target);
        refreshActor(target, false);
        return {};
    }
};

template<class Change>
bool queueRequest(RE::Actor* actor, Change change) {
    if (!actor || !currentWorld().tasks || !currentWorld().enabled) return false;
    const auto id = actor->formID;
    std::unique_lock lock(actors().mutex);
    if (!currentWorld().enabled || !change.valid()) return false;
    auto owner = actors().pinActor(actor);
    if (!owner) return false;
    const auto ticket = Change::channel().begin(id, owner);
    if (!ticket) return false;
    actors().coats.invalidateSurfaceAudit(id);
    if (auto* state = actors().boundState(actor)) change.admit(*state, *ticket);
    lock.unlock();
    // Only the main task resolves the pinned actor. The pool retains the last
    // intrusive reference even if the task finishes before this callback returns.
    currentWorld().tasks->AddTask([id, owner = std::move(owner), ticket = *ticket, change = std::move(change)]() mutable {
        std::lock_guard lock(actors().mutex);
        const auto& channel = Change::channel();
        if (!currentWorld().enabled || !channel.owns(id, ticket)) return;
        auto* target = owner->actor.get();
        std::string error;
        if (!target || !claw::mayRunActorRequest(target, RE::TESForm::LookupByID<RE::Actor>(id), target->formID == id, target->IsDeleted()) ||
            !target->GetActorBase())
            error = channel.lostActor;
        else error = change.apply(target, ticket);
        channel.finish(id, ticket, std::move(error));
    });
    return true;
}

std::vector<RE::BSFixedString> vmStrings(const std::vector<std::string>& values) {
    return {values.begin(), values.end()};
}
std::vector<RE::BSFixedString> presetNames(RE::StaticFunctionTag*, bool female) {
    std::lock_guard lock(actors().mutex);
    return vmStrings(presets().names(female ? claw::Sex::female : claw::Sex::male));
}

bool assignPreset(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString name) {
    return queueRequest(actor, BodyRequest{Operation::assign, name.c_str()});
}

// VM reads hold mutex throughout. Diagnostics keep the bound record even when
// its values are quarantined. Only the surface audit also requires a loaded model.
const State* cachedState(const RE::Actor* actor) {
    return currentWorld().enabled ? actors().readableState(actor) : nullptr;
}
const State* auditState(const RE::Actor* actor) {
    const auto* state = cachedState(actor);
    return state && state->status != Status::unloaded ? state : nullptr;
}
std::optional<std::string> cachedSurfaceAudit(const RE::Actor* actor) {
    // No scene access. Both transports read exactly once, even for an empty payload.
    if (!auditState(actor)) return std::nullopt;
    return actors().coats.surfaceAudit(actor->formID);
}
bool requestCoatSurfaceAudit(RE::StaticFunctionTag*, RE::Actor* actor) {
    if (!actor || !currentWorld().tasks || !currentWorld().enabled) return false;
    std::unique_lock lock(actors().mutex);
    const auto* state = auditState(actor);
    if (!state) return false;
    auto owner = actors().pinActor(actor); if (!owner) return false;
    const auto id = actor->formID;
    const auto token = actors().coats.beginSurfaceAudit(id); if (!token) return false;
    const auto world = currentWorld().epoch.load(), runtime = state->runtimeSerial;
    lock.unlock();
    auto sample = [id, token, world, runtime, owner = std::move(owner)] {
        std::lock_guard lock(actors().mutex);
        const auto cancel = [&] { actors().coats.cancelSurfaceAudit(id, token); };
        auto* target = owner->actor.get();
        auto* found = actors().find(id);
        if (!currentWorld().enabled || world != currentWorld().epoch || !found || found->quarantined ||
            found->runtimeSerial != runtime || !boundTo(*found, target) ||
            !claw::mayRunActorRequest(target, RE::TESForm::LookupByID<RE::Actor>(id), target && target->formID == id, !target || target->IsDeleted()) ||
            !target->Is3DLoaded() || !target->Get3D(false)) { cancel(); return; }
        (void)actors().coats.sampleSurfaceAudit(target, token);
    };
    try { currentWorld().tasks->AddTask(std::move(sample)); }
    catch (...) {
        lock.lock();
        if (world == currentWorld().epoch) actors().coats.cancelSurfaceAudit(id, token);
        return false;
    }
    return true;
}
RE::BSFixedString coatSurfaceAudit(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    const auto payload = cachedSurfaceAudit(actor);
    return payload ? RE::BSFixedString(*payload) : RE::BSFixedString{};
}
std::vector<RE::BSFixedString> coatSurfaceAuditChunks(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    const auto payload = cachedSurfaceAudit(actor);
    if (!payload) return {};
    return vmStrings(claw::appearance::coatAuditChunks(*payload));
}
std::optional<float> cachedHumanTrait(const RE::Actor* actor, std::string_view source) {
    const auto* state = cachedState(actor);
    if (!state || !claw::humanTraitSource(source)) return std::nullopt;
    return state->humanTraits.lookup(source, state->sex);
}
bool hasHumanTrait(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString source) {
    std::lock_guard lock(actors().mutex);
    return cachedHumanTrait(actor, source.c_str()).has_value();
}
float humanTrait(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString source) {
    std::lock_guard lock(actors().mutex);
    return cachedHumanTrait(actor, source.c_str()).value_or(0.F);
}
RE::BSFixedString appearanceStatus(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    return cachedState(actor) ? RE::BSFixedString(actors().coats.status(actor->formID)) : RE::BSFixedString{};
}
std::vector<RE::BSFixedString> coatPatterns(RE::StaticFunctionTag*) {
    std::lock_guard lock(actors().mutex);
    return vmStrings(actors().coats.patterns());
}
bool setCoatPattern(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString id) {
    return queueRequest(actor, CoatRequest{std::string(id.c_str())});
}
bool clearCoatPattern(RE::StaticFunctionTag*, RE::Actor* actor) { return queueRequest(actor, CoatRequest{}); }
RE::BSFixedString coatPattern(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    return cachedState(actor) ? RE::BSFixedString(actors().coats.pattern(actor->formID)) : RE::BSFixedString{};
}
RE::BSFixedString appliedCoatPattern(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    return cachedState(actor) ? RE::BSFixedString(actors().coats.appliedPattern(actor->formID)) : RE::BSFixedString{};
}
RE::BSFixedString coatPatternStatus(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    const auto* state = actors().readableState(actor);
    if (const auto* request = actors().coatRequests.find(actor, state))
        return RE::BSFixedString(request->error.empty() ? "coat request pending" : "coat request failed: " + request->error);
    return currentWorld().enabled && state ? RE::BSFixedString(actors().coats.patternStatus(actor->formID)) : RE::BSFixedString{};
}
RE::BSFixedString assigned(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    const auto* state = cachedState(actor);
    return state && !state->link.enabled() ? RE::BSFixedString(state->preset) : RE::BSFixedString{};
}
RE::BSFixedString morphFamily(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    const auto* state = cachedState(actor);
    return state && state->link.enabled() ? RE::BSFixedString(state->link.profile) : RE::BSFixedString{};
}
struct BodyStatus {
    Status code{Status::unknown};
    const std::string* error{}; // Borrowed under the actor-state lock.
};
BodyStatus bodyStatus(RE::Actor* actor) {
    const State* state{};
    if (currentWorld().enabled) {
        state = actors().boundState(actor);
        if (const auto* request = actors().bodyRequests.find(actor, state))
            return {request->error.empty() ? Status::pending : Status::error, &request->error};
    }
    // World disarm can run under initialWorldMutex while this callback holds mutex.
    if (!currentWorld().enabled || !state) return {};
    return {state->status, &state->error};
}
std::int32_t getStatus(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    return static_cast<std::int32_t>(bodyStatus(actor).code);
}
RE::BSFixedString lastError(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex);
    const auto* error = bodyStatus(actor).error;
    return error ? RE::BSFixedString(*error) : RE::BSFixedString{};
}
float ownMorph(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString name) {
    std::lock_guard lock(actors().mutex);
    const auto* state = cachedState(actor);
    if (!state || state->status != Status::applied || actors().bodyRequests.find(actor, state)) return 0;
    const auto value = state->cache.find(name.c_str());
    return value == state->cache.end() ? 0 : value->second;
}
float humanWeight(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex); const auto* state = cachedState(actor);
    return state ? state->humanWeight : -1.0F;
}
float beastWeight(RE::StaticFunctionTag*, RE::Actor* actor) {
    std::lock_guard lock(actors().mutex); const auto* state = cachedState(actor);
    return state ? state->beastWeight : -1.0F;
}
bool clearRequest(RE::StaticFunctionTag*, RE::Actor* actor) { return queueRequest(actor, BodyRequest{Operation::clear}); }
bool refreshRequest(RE::StaticFunctionTag*, RE::Actor* actor) { return queueRequest(actor, BodyRequest{Operation::refresh}); }
bool configureMorphLink(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString profile,
    std::vector<RE::BSFixedString> sources, std::vector<RE::BSFixedString> targets, std::vector<float> gains, std::vector<float> caps) {
    // Retain the established Papyrus parallel-array API bound. Family XML and
    // co-save v8 use the shared 256-rule budget without Papyrus array transport.
    if (sources.size() > 128 || targets.size() != sources.size() || gains.size() != sources.size() || caps.size() != sources.size()) return false;
    claw::MorphLink link; link.profile = profile.c_str();
    if (!claw::profileIdentifier(link.profile)) return false;
    for (std::size_t index = 0; index < sources.size(); ++index)
        link.rules.push_back({sources[index].c_str(), targets[index].c_str(), gains[index], caps[index]});
    if (!link.canonicalize(claw::Sex::male)) return false;
    return queueRequest(actor, BodyRequest{Operation::configureMorphLink, {}, std::move(link)});
}
bool disableMorphLink(RE::StaticFunctionTag*, RE::Actor* actor) { return queueRequest(actor, BodyRequest{Operation::disableMorphLink}); }
bool configureMorphFamily(RE::StaticFunctionTag*, RE::Actor* actor, RE::BSFixedString profileID) {
    std::unique_lock lock(actors().mutex);
    const auto* profile = profiles().find(profileID.c_str());
    if (!profile) return false;
    auto link = profile->link;
    const auto sex = profile->sex;
    lock.unlock();
    return queueRequest(actor, BodyRequest{Operation::configureMorphLink, {}, std::move(link), sex});
}
std::vector<RE::BSFixedString> morphFamilies(RE::StaticFunctionTag*, bool female) {
    std::lock_guard lock(actors().mutex);
    return vmStrings(profiles().names(female ? claw::Sex::female : claw::Sex::male));
}
} // namespace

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
    registerSourcePapyrus(vm, script);
    registerPhysicsPapyrus(vm);
    return true;
}

} // namespace claw::runtime
