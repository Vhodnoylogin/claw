#pragma once
#include "claw/HumanTraits.h"
#include "claw/MorphLink.h"
#include "claw/PhysicsAuthority.h"
#include "claw/RequestOwnership.h"
#include "claw/TargetModelAvailability.h"
#include "claw/VRBodyState.h"
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include <array>
#include <cstdint>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <string>

namespace claw::appearance { class Runtime; }

namespace claw::runtime {

enum class SessionReset;
inline constexpr std::size_t maxActors = 8192;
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

struct TargetModelSample {
    RE::NiPointer<RE::NiAVObject> root;
    std::array<RE::NiPointer<RE::BSGeometry>, claw::targetModelRoles.size()> roles;
    claw::TargetModelObservation observation;
};
TargetModelSample sampleTargetModel(RE::Actor* actor);

// Each channel always writes and reads its own state witness, even when both share a pin.
class ActorRequestChannel {
    friend class ActorRuntime;
    claw::RequestLedger<Pin>& ledger;
    const std::map<RE::Actor*, Pin>& pins;
    claw::RequestBinding State::* latest;

    ActorRequestChannel(claw::RequestLedger<Pin>& requests, const std::map<RE::Actor*, Pin>& owners,
                        claw::RequestBinding State::* witness, const char* failure)
        : ledger(requests), pins(owners), latest(witness), lostActor(failure) {}

public:
    const char* const lostActor;
    std::optional<claw::RequestToken> begin(RE::FormID id, const Pin& owner) const;
    bool owns(RE::FormID id, claw::RequestToken ticket) const;
    void finish(RE::FormID id, claw::RequestToken ticket, std::string error) const;
    void bind(State& state, claw::RequestToken ticket) const { state.*latest = {ticket, state.runtimeSerial}; }
    const claw::RequestLedger<Pin>::Request* find(RE::Actor* actor, const State* state) const;
};

// All borrowed states, requests and coat observations are valid only under
// mutex. Only the registry creates, rebinds, quarantines or erases identities.
// Its co-save methods are defined in Serialization.cpp.
class ActorRuntime final {
    using ActorStates = std::map<RE::FormID, State>;
    ActorStates states;
    std::map<RE::Actor*, Pin>& pins;
    claw::RequestChannels<Pin> requestChannels{maxActors};
    std::uint64_t nextPinSerial{1}, nextRuntimeSerial{1};
    std::uint64_t namespaceID{}, nextIdentity{1};
    RE::TESRace* beastRace_{};

    void bindRuntime(State&, RE::Actor*, const RE::ActorHandle&);
    void quarantine(ActorStates::iterator, std::string error);
    void quarantineOnTask(ActorStates::iterator, std::string error);
    ActorStates::iterator eraseActor(ActorStates::iterator, std::uint64_t requestOwner);

public:
    ActorRuntime();
    std::recursive_mutex mutex;
    claw::appearance::Runtime& coats;
    const ActorRequestChannel bodyRequests{requestChannels.body(), pins, &State::latestRequest,
        "original actor reference is deleted or no longer owns its FormID"};
    const ActorRequestChannel coatRequests{requestChannels.coat(), pins, &State::latestCoatRequest,
        "original coat actor is deleted or no longer owns its FormID"};

    const ActorStates& all() const { return states; }
    std::uint64_t saveNamespace() const { return namespaceID; }
    RE::TESRace* beastRace() const { return beastRace_; }
    State* find(RE::FormID id);
    State* boundState(const RE::Actor* actor);
    const State* readableState(const RE::Actor* actor);
    Pin pinActor(RE::Actor* actor);

    // Main tasks only. An initializer runs once for a new identity, before
    // commit. Passing nullptr deliberately skips automatic family adoption.
    using Initializer = bool (*)(RE::Actor*, RE::FormID, State&);
    State* stateFor(RE::Actor* actor, bool create, Initializer initialize);
    void resolveBeastRace();
    void checkRuntimeInstances();
    void collectActorPins();

    void revokeAdvertisedSources();
    void reset(SessionReset reason);
    void save(SKSE::SerializationInterface*);
    void load(SKSE::SerializationInterface*);
    void deleted(RE::VMHandle handle);
};
ActorRuntime& actors() noexcept;

std::uint64_t newNamespace();
bool currentOwner(RE::Actor* actor);
bool boundTo(const State& state, const RE::Actor* actor);
std::optional<claw::Sex> npcSex(const RE::TESNPC* base);
void logError(State& state, std::string reason, Status status = Status::error);
void revokeSourceBootstrap(State& state);

} // namespace claw::runtime
