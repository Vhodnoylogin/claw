#include "MorphRuntime.h"
#include "ActorRuntime.h"
#include "PhysicsRuntime.h"
#include "Runtime.h"
#include "VRPlayerRig.h"
#include "claw/Appearance.h"
#include "claw/BodyFamilyBindings.h"
#include "claw/CoatMatrix.h"
#include "claw/MorphOwnership.h"
#include "claw/MorphProfiles.h"
#include "claw/Preset.h"
#include "claw/SourceBootstrapPolicy.h"
#include <IPluginInterface.h>
#if defined(CLAW_OBODY_API_HEADER)
#include CLAW_OBODY_API_HEADER // Official public protocol, optional external SDK.
#endif
#include <atomic>
#include <cmath>
#include <exception>
#include <filesystem>
#include <limits>
#include <set>
#include <stdexcept>
#include <utility>
#include <vector>

#ifdef interface
#undef interface
#endif

namespace claw::runtime {

namespace {
constexpr float epsilon = 0.0001F;
claw::Catalog catalog;
claw::MorphProfileCatalog morphProfiles;
claw::BodyFamilyBindings bodyFamilyBindings;
std::set<RE::FormID> bodyBindingWarnings; // Bounded diagnostics; never selects or persists a family.
IBodyMorphInterface* morphs{};
IOverrideInterface* appearanceOverrides{};
std::optional<claw::appearance::CoatMatrix> coatMatrix;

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
            obodyStockGenerationEpoch.exchange(providerEpoch) != providerEpoch && currentWorld().tasks) {
            // The provider's internal CanDistribute path established the actual
            // save's distribution key. No actor or provider operation crosses here.
            currentWorld().tasks->AddTask([providerEpoch] {
                if (!currentWorld().enabled || !obodyApiReady || obodyProviderEpoch != providerEpoch ||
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

::TESObjectREFR* skeeReference(RE::Actor* actor) {
    // SKEE's ABI takes the actual reference object, never a Papyrus handle or an
    // Actor sub-interface. First perform the SDK's typed base conversion; only
    // the official header's opaque global namespace spelling needs bridging.
    auto* reference = static_cast<RE::TESObjectREFR*>(actor);
    return reinterpret_cast<::TESObjectREFR*>(reference);
}

bool revokeIfAssigned(RE::Actor* actor, State& state) {
    // A provider key with a zero aggregate is still an existing assignment.
    for (const auto& [name, value] : state.link.sourceValues) {
        if (claw::morphSourceKind(name) != 0) continue;
        if (value != 0 || morphs->HasBodyMorphName(skeeReference(actor), name.c_str())) {
            revokeSourceBootstrap(state);
            return true;
        }
    }
    return false;
}

claw::BodyFamilySelection automaticFamily(RE::Actor* actor, claw::Sex sex) {
    const auto fallback = claw::BodyFamilySelection{morphProfiles.defaultFor(sex)};
    if (bodyFamilyBindings.empty()) return fallback;
    actors().resolveBeastRace();
    auto* race = actor->GetRace();
    // A wolf mesh cannot identify its former body. Existing saved/manual links
    // bypass new adoption, and originally-beast actors retain the sex default.
    if (!claw::humanSourceEligible(actors().beastRace() ? actors().beastRace()->GetFormID() : 0,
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

bool pendingActorRequest(RE::Actor* actor) {
    const auto* request = actors().bodyRequests.find(actor, actors().boundState(actor));
    return request && request->error.empty();
}
bool sourcePolicyAllows(const State& state, RE::Actor* actor) {
    return claw::SourceBootstrapPolicy{state.adoptedDefault, state.firstSeenBeast, state.observedHuman,
        state.humanWeight >= 0, state.sourceRevoked, state.suppressed, state.quarantined,
        state.sourceClaimed, pendingActorRequest(actor), state.link.hasProviderSources()}.allows();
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
    if (!currentWorld().enabled || !obodySourcePopulationEnabled || !morphs || !sourceProviderReady() ||
        !sourcePolicyAllows(state, actor) ||
        !currentOwner(actor) || !boundTo(state, actor) || !state.link.enabled() || !state.link.captured ||
        state.beastWeight < 0 || state.status != Status::applied || actor->GetRace() != actors().beastRace() ||
        !actor->Is3DLoaded() || !actor->Get3D()) return false;
    const auto witness = std::as_const(state.runtimeHandle).get();
    const auto* base = actor->GetActorBase();
    const auto* declared = morphProfiles.defaultFor(state.sex);
    const auto root = reinterpret_cast<std::uintptr_t>(actor->Get3D());
    const float rawWeight = base ? base->weight : std::numeric_limits<float>::quiet_NaN();
    if (!witness || witness.get() != actor || !base || !std::isfinite(rawWeight) || rawWeight < 0 || rawWeight > 100 ||
        npcSex(base) != state.sex || !declared || declared->id != state.link.profile || state.lastRoot != root ||
        (state.defaultRoot && state.defaultRoot != root) || state.link.sourceValues.empty()) return false;
    if (revokeIfAssigned(actor, state)) return false;
    try { captureSources(actor, state.link, state.sex, state.humanTraits); }
    catch (const std::exception&) { return false; }
    return !revokeIfAssigned(actor, state);
}

State* sourceCandidateCached(RE::Actor* actor, std::int32_t token, bool ready) {
    if (!actor || token <= 0 || !currentWorld().enabled || !obodySourcePopulationEnabled || !morphs || !sourceProviderReady()) return nullptr;
    auto* found = actors().find(actor->formID);
    if (!found) return nullptr;
    auto& state = *found;
    return sourcePolicyAllows(state, actor) && boundTo(state, actor) && state.humanWeight < 0 && state.sourceAdvertised &&
        state.sourceToken == static_cast<std::uint32_t>(token) && state.sourceWorld == currentWorld().epoch &&
        state.sourceProviderEpoch == obodyProviderEpoch &&
        state.sourceRuntime == state.runtimeSerial && state.sourceSex == state.sex && state.sourceProfile == state.link.profile &&
        state.sourceRoot == state.lastRoot && state.status == Status::applied && (!ready || state.sourceReady) ? &state : nullptr;
}

bool enableOBodySourcePopulation(RE::StaticFunctionTag*, bool optIn) {
    std::lock_guard lock(actors().mutex);
    if (optIn && (!currentWorld().enabled || !currentWorld().tasks || !morphs || !sourceProviderReady() ||
        !morphProfiles.valid() || (!morphProfiles.defaultFor(claw::Sex::male) && !morphProfiles.defaultFor(claw::Sex::female)))) return false;
    obodySourcePopulationEnabled = optIn;
    if (!optIn) actors().revokeAdvertisedSources();
    return true;
}

std::int32_t oBodySourceStatus(RE::StaticFunctionTag*) {
#if defined(CLAW_OBODY_API_HEADER)
    if (!obodyApiAvailable) return 0;
    if (!currentWorld().enabled || !obodyApiReady) return 1;
    if (!sourceProviderReady()) return 2;
    std::lock_guard lock(actors().mutex);
    return obodySourcePopulationEnabled ? 4 : 3;
#else
    return 0;
#endif
}

bool requestSourceBootstrap(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t token) {
    std::unique_lock lock(actors().mutex);
    auto* state = sourceCandidateCached(actor, token, false);
    if (!state || !currentWorld().tasks || state->sourceValidationPending || state->sourceReady) return false;
    auto owner = actors().pinActor(actor);
    if (!owner) return false;
    state->sourceValidationPending = true;
    const auto id = actor->formID;
    const auto world = currentWorld().epoch.load();
    const auto runtime = state->runtimeSerial;
    lock.unlock();
    auto validate = [owner = std::move(owner), token, world, runtime] {
        std::lock_guard lock(actors().mutex);
        auto* actor = owner->actor.get();
        if (world != currentWorld().epoch) return;
        auto* state = sourceCandidateCached(actor, token, false);
        if (!state || state->runtimeSerial != runtime || !state->sourceValidationPending) return;
        state->sourceValidationPending = false;
        if (!sourceBootstrapLive(actor, *state) || reinterpret_cast<std::uintptr_t>(actor->Get3D()) != state->sourceRoot) {
            revokeSourceBootstrap(*state); return;
        }
        state->sourceReady = true;
        sourceBootstrapEvent(actor, *state, true);
    };
    try { currentWorld().tasks->AddTask(std::move(validate)); }
    catch (...) {
        lock.lock();
        auto* found = actors().find(id);
        if (world == currentWorld().epoch && found && found->runtimeSerial == runtime &&
            found->sourceToken == static_cast<std::uint32_t>(token)) found->sourceValidationPending = false;
        return false;
    }
    return true;
}

bool claimSourceBootstrap(RE::StaticFunctionTag*, RE::Actor* actor, std::int32_t token) {
    std::lock_guard lock(actors().mutex);
    auto* state = sourceCandidateCached(actor, token, true);
    if (!state) return false;
    state->sourceClaimed = true; state->sourceReady = false; // One atomic lease claim, never an OBody/SKEE transaction.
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

bool readback(RE::Actor* actor, const claw::Morphs& expected) {
    try { return claw::verifyOwnedMorphs(expected, ownMorphSnapshot(actor), epsilon); }
    catch (const std::exception&) { return false; }
}

bool clearOwnMorphs(RE::Actor* actor) {
    // Snapshot first, then mutate only this exact key. Removed/custom names do
    // not depend on whichever matrix or compiled public list is installed now.
    try {
        return claw::clearOwnedMorphs(ownMorphSnapshot(actor), [actor](const std::string& name) {
            morphs->ClearMorph(skeeReference(actor), name.c_str(), claw::morphKey);
        }, [actor] { return ownMorphSnapshot(actor); }, epsilon);
    } catch (const std::exception&) { return false; }
}
} // namespace

const claw::Catalog& presets() { return catalog; }
const claw::MorphProfileCatalog& profiles() { return morphProfiles; }
void resetSourcePopulation() { obodySourcePopulationEnabled = false; }

void registerSourcePapyrus(RE::BSScript::IVirtualMachine* vm, const char* script) {
    vm->RegisterFunction("EnableOBodySourcePopulation", script, enableOBodySourcePopulation);
    vm->RegisterFunction("GetOBodySourceStatus", script, oBodySourceStatus);
    vm->RegisterFunction("RequestSourceBootstrap", script, requestSourceBootstrap);
    vm->RegisterFunction("ClaimSourceBootstrap", script, claimSourceBootstrap);
}

void exchangeProviders() {
    exchange();
    exchangeOBodyReadiness();
}

void loadConfiguration() {
    try { catalog.loadDirectory(presetDirectory(), true); }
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
    coatMatrix.reset();
    try {
        auto matrix = claw::appearance::CoatMatrix::loadFile(dataRoot / claw::appearance::coatMatrixRelativePath);
        auto mapping = claw::appearance::CoatMapping::parse(
            claw::config::readXml(dataRoot / claw::appearance::coatMappingRelativePath, 65536));
        mapping.checkOutputs(matrix.evaluate({}, 0));
        claw::appearance::CoatLibrary materials;
        if (mapping.usesExternalMaterials())
            materials = claw::appearance::CoatLibrary::parse(
                claw::config::readXml(dataRoot / claw::appearance::coatLibraryRelativePath, 131072));
        actors().coats.setLibrary(std::move(materials), dataRoot);
        actors().coats.setCoatMapping(std::move(mapping));
        coatMatrix = std::move(matrix);
        SKSE::log::info("CLAW coat matrix and configured material mapping loaded");
    } catch (const std::exception& error) {
        actors().coats.unavailableCoatMapping(error.what());
        SKSE::log::warn("CLAW coat adapter unavailable: {}", error.what());
    }
}

bool morphProviderAvailable() { return morphs != nullptr; }
float effectiveMorph(RE::Actor* actor, const char* name) {
    return morphs->GetBodyMorphs(skeeReference(actor), name);
}
void applyObservedMorphs(RE::Actor* actor) {
    actors().coats.invalidateSurfaceAudit(actor->GetFormID());
    morphs->ApplyBodyMorphs(skeeReference(actor), false);
}

void captureSources(RE::Actor* actor, claw::MorphLink& link, claw::Sex boundSex, claw::HumanTraits& humanTraits) {
    const auto* base = actor->GetActorBase();
    const auto currentSex = npcSex(base);
    if (!currentSex) throw std::runtime_error("actor has no readable NPC sex");
    if (const auto error = link.bindingError(boundSex, *currentSex); !error.empty()) throw std::runtime_error(std::string(error));
    actors().resolveBeastRace();
    const auto* race = actor->GetRace();
    if (!actors().beastRace() || !race) throw std::runtime_error("current race unavailable for human trait capture");
    // Capture only while actually human. Never infer human history from a born
    // wolf's base NPC, or recapture FaceData after the transformation.
    auto stagedTraits = humanTraits;
    if (stagedTraits.observed() && (stagedTraits.npc != base->GetFormID() || stagedTraits.sex != boundSex)) stagedTraits = {};
    if (claw::humanSourceEligible(actors().beastRace()->GetFormID(), race->GetFormID(), race->HasKeywordString("ActorTypeNPC"))) {
        using M = RE::TESNPC::FaceData::Morphs;
        static_assert(M::kNose_LongShort == 0 && M::kJaw_NarrowWide == 3 && M::kJaw_ForwardBack == 4 &&
            M::kChin_NarrowWide == 14 && M::kChin_UnderbiteOverbite == 16);
        const auto* faceNPC = base->GetRootFaceNPC();
        const auto* face = faceNPC ? faceNPC->faceData : nullptr;
        const auto height = claw::humanReferenceHeight(base->height,
            race->data.height[static_cast<std::size_t>(*currentSex)],
            static_cast<float>(actor->GetReferenceRuntimeData().refScale));
        stagedTraits.observe(race->GetFormID(), base->GetFormID(), faceNPC ? faceNPC->GetFormID() : 0,
            *currentSex, height, [face](std::uint32_t slot) -> std::optional<float> {
                return face ? std::optional<float>{face->morphs[slot]} : std::nullopt;
            });
    }
    const auto previous = ownMorphSnapshot(actor);
    if (const auto conflict = link.sourceConflict(previous); !conflict.empty())
        throw std::runtime_error("human source overlaps an existing CLAW-owned output; clear before rebinding: " + conflict);
    link.captureActor([actor](std::string_view name) { return effectiveMorph(actor, name.data()); },
        base->weight, [&](std::string_view source) { return stagedTraits.input(source, boundSex); });
    humanTraits = std::move(stagedTraits);
}

bool adoptDefaults(RE::Actor* actor, RE::FormID id, State& state) {
    const auto family = automaticFamily(actor, state.sex);
    if (family.blocked()) {
        if (bodyBindingWarnings.size() < maxActors && bodyBindingWarnings.emplace(id).second)
            SKSE::log::warn("CLAW actor {:08X}: ambiguous or invalid skin family binding; automatic adoption withheld", id);
        return false;
    }
    if (const auto* profile = family.profile) {
        if (!morphs) return false; // No empty identity is minted before a full source capture.
        auto link = profile->link;
        try { captureSources(actor, link, state.sex, state.humanTraits); }
        catch (const std::exception& error) { SKSE::log::warn("CLAW default family source capture: {}", error.what()); return false; }
        state.link = std::move(link);
        state.adoptedDefault = true;
        actors().resolveBeastRace();
        state.firstSeenBeast = actors().beastRace() && actor->GetRace() == actors().beastRace();
        state.defaultRoot = reinterpret_cast<std::uintptr_t>(actor->Get3D());
        revokeIfAssigned(actor, state);
    }
    return true;
}

void offerSourceBootstrap(RE::Actor* actor) {
    if (!actor) return;
    auto* found = actors().find(actor->GetFormID());
    if (!found || !boundTo(*found, actor)) return;
    auto& state = *found;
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
    state.sourceWorld = currentWorld().epoch.load(); state.sourceRuntime = state.runtimeSerial;
    state.sourceProviderEpoch = obodyProviderEpoch.load();
    state.sourceRoot = root; state.sourceSex = state.sex; state.sourceProfile = state.link.profile;
    sourceBootstrapEvent(actor, state, false);
}

void refreshActor(RE::Actor* actor, bool force) {
    // Called exclusively from a task. Do not move this into a native/event/timer.
    if (!currentOwner(actor) || !actor->GetActorBase()) return;
    actors().resolveBeastRace();
    const auto* currentRace = actor->GetRace();
    const bool beast = actors().beastRace() && currentRace == actors().beastRace(); // current race, never NPC base race
    const bool human = claw::humanSourceEligible(actors().beastRace() ? actors().beastRace()->GetFormID() : 0,
        currentRace ? currentRace->GetFormID() : 0, currentRace && currentRace->HasKeywordString("ActorTypeNPC"));
    const auto actorSex = npcSex(actor->GetActorBase());
    const bool defaultDeclared = actorSex && (morphProfiles.defaultFor(*actorSex) || bodyFamilyBindings.hasSex(*actorSex));
    State* state = actors().stateFor(actor, beast || defaultDeclared, adoptDefaults);
    if (!state || state->quarantined || !boundTo(*state, actor)) return;
    if (!observePhysicsContext(actor, *state)) state->physicsAuthority.reject(claw::PhysicsRejection::identity);
    if (!actorSex) {
        if (state->vrBody) { state->vrBody.reset(); collectPins(); }
        logError(*state, "actor has no readable NPC sex"); return;
    }
    const auto desiredSex = *actorSex;
    if (state->sex != desiredSex && claw::mayReselectPlayerDefault(
            actor == RE::PlayerCharacter::GetSingleton(), human, state->adoptedDefault, state->sex, desiredSex,
            state->firstSeenBeast || state->beastWeight >= 0 || state->suppressed || state->sourceClaimed ||
                !state->preset.empty() || !state->cache.empty(), pendingActorRequest(actor))) {
        // Stage a new family and its sources together. Never reuse another body's
        // traits or silently fall back to an unlinked policy on missing inputs.
        State next;
        next.sex = desiredSex;
        if (adoptDefaults(actor, actor->GetFormID(), next) && next.adoptedDefault) {
            revokeSourceBootstrap(*state);
            state->sex = desiredSex;
            state->link = std::move(next.link);
            state->humanTraits = std::move(next.humanTraits);
            state->humanTraitWarning.clear();
            state->dirty = true;
            SKSE::log::info("CLAW player initial body family selected again before first transformation");
        }
    }
    auto view = observePlayerBody(actor, *state, beast);
    const bool bindingMismatch = !state->link.bindingError(state->sex, desiredSex).empty();
    if (bindingMismatch) revokeSourceBootstrap(*state);
    refreshPlayerRig(actor, *state, view, beast, bindingMismatch, desiredSex);
    const auto* weightBase = actor->GetActorBase();
    const float rawNPCWeight = weightBase ? weightBase->weight : std::numeric_limits<float>::quiet_NaN();
    const float observedWeight = std::isfinite(rawNPCWeight) && rawNPCWeight >= 0 && rawNPCWeight <= 100 ? rawNPCWeight / 100.0F : -1.0F;
    if (beast) state->beastWeight = observedWeight;
    else if (human) { state->humanWeight = observedWeight; state->observedHuman = true; revokeSourceBootstrap(*state); }
    if (!actor->Is3DLoaded() || !actor->Get3D(false)) { actors().coats.restore(actor); state->status = Status::unloaded; state->dirty = true; return; }
    if (beast && currentWorld().vr && actor->IsPlayerRef()) actors().coats.observeBeastTint(actor, currentWorld().appearanceRevision.load());
    if (human && !bindingMismatch) actors().coats.captureHuman(actor, currentWorld().appearanceRevision.load());
    if (!beast || state->suppressed || bindingMismatch) actors().coats.restore(actor);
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
            if (state->adoptedDefault && !state->sourceRevoked) revokeIfAssigned(actor, *state);
        } catch (const std::exception& error) { sourceError = error.what(); }
    }
    const auto root = reinterpret_cast<std::uintptr_t>(actor->Get3D(false));
    if (!beast || state->suppressed || bindingMismatch) {
        bool hasOwnValue = false;
        // Zero-valued names can still affect a provider's aggregate policy.
        try { hasOwnValue |= !ownMorphSnapshot(actor).empty(); }
        catch (const std::exception&) { hasOwnValue = true; }
        if (force || state->dirty || hasOwnValue || state->lastRoot != root) {
            actors().coats.invalidateSurfaceAudit(actor->GetFormID());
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
            const auto [preset, reassigned] = catalog.select(state->preset, state->sex, desiredSex,
                                                             actors().saveNamespace(), state->identity);
            if (!preset && reassigned) throw std::runtime_error("no presets for this actor's sex");
            if (!preset) throw std::runtime_error("saved preset missing or has wrong family: " + state->preset);
            if (reassigned) {
                state->preset = preset->name; state->sex = desiredSex; state->dirty = true;
            }
            weight = actor->GetActorBase()->weight;
            return claw::interpolate(*preset, weight);
        });
    }
    catch (const std::exception& error) { logError(*state, error.what()); return; }
    // Stored coefficient readback alone cannot establish that a wolf model
    // exists (custom NPC skins can omit its armature). Observe on every beast
    // refresh, including matching coefficients under an unchanged world root.
    const auto modelWorld = currentWorld().epoch.load(), modelRuntime = state->runtimeSerial;
    const auto* modelBase = actor->GetActorBase();
    const auto targetModel = view.model ? std::move(*view.model) : sampleTargetModel(actor);
    const auto modelCurrent = [&](const TargetModelSample& sampled) {
        return currentWorld().enabled && modelWorld == currentWorld().epoch.load() && state->runtimeSerial == modelRuntime &&
            currentOwner(actor) && boundTo(*state, actor) && modelBase && actor->GetActorBase() == modelBase &&
            npcSex(modelBase) == desiredSex && actor->GetRace() == actors().beastRace() && actor->Is3DLoaded() &&
            actor->Get3D(false) == targetModel.root.get() && reinterpret_cast<std::uintptr_t>(targetModel.root.get()) == root &&
            currentPlayerBody(actor, *state, view, sampled);
    };
    const auto requireTargetModel = [&](const claw::TargetModelObservation& actual, bool current) {
        const auto availability = claw::targetModelAvailability(actual, current);
        if (availability == claw::TargetModelAvailability::ready) return true;
        state->dirty = true;
        invalidatePhysics(actor->GetFormID());
        const auto* stamp = state->physicsAuthority.stamp();
        if (current && stamp && stamp->beast && !stamp->loaded && claw::awaitingFirstWolfBody(actual, false)) {
            state->status = Status::pending;
            return false;
        }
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
        actors().coats.invalidateSurfaceAudit(actor->GetFormID());
        if (!clearOwnMorphs(actor)) { logError(*state, "own-key preparation readback failed"); return; }
        // Recheck race/model immediately before writes; all operations stay on this main-thread task.
        const auto vrBeforeWrite = view.lease ? std::optional{sampleTargetModel(actor)} : std::nullopt;
        const auto& beforeWrite = vrBeforeWrite ? *vrBeforeWrite : targetModel;
        if (!requireTargetModel(beforeWrite.observation, modelCurrent(beforeWrite))) return;
        for (const auto& [name, value] : expected) if (value != 0)
            morphs->SetMorph(skeeReference(actor), name.c_str(), claw::morphKey, value);
        morphs->ApplyBodyMorphs(skeeReference(actor), false);
        invalidatePhysics(actor->GetFormID());
        if (!readback(actor, expected)) { logError(*state, "SKEE own morph readback differs from requested values"); return; }
    }
    claw::appearance::CoatValues coatOutputs;
    if (coatMatrix) {
        coatOutputs = coatMatrix->evaluate(actors().coats.humanColours(actor->formID),
            claw::appearance::coatSeed(actors().saveNamespace(), state->identity));
    }
    (void)actors().coats.applyWolf(actor, appearanceOverrides, actors().saveNamespace(), state->identity, std::move(coatOutputs));
    // Provider/model updates may replace parts without replacing the skeleton.
    // Reobserve after side effects; neither stale geometry nor a coat bool can
    // publish applied. Optional/missing first-person roles are not requirements.
    const auto finalModel = sampleTargetModel(actor);
    const bool sameModel = finalModel.root == targetModel.root && finalModel.roles == targetModel.roles;
    if (!requireTargetModel(finalModel.observation, sameModel && modelCurrent(finalModel))) return;
    state->sex = desiredSex; state->cache = std::move(expected); state->lastRoot = root; state->lastWeight = weight;
    state->dirty = false; state->status = Status::applied; state->error.clear();
}

} // namespace claw::runtime
