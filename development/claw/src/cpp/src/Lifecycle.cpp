#include "Runtime.h"
#include "ActorRuntime.h"
#include "MorphRuntime.h"
#include "PhysicsRuntime.h"
#include "VRPlayerRig.h"
#include "claw/Appearance.h"
#include "claw/PhysicsContactRoute.h"
#include <RE/T/TESEquipEvent.h>
#include <algorithm>
#include <chrono>
#include <set>
#include <thread>

namespace claw::runtime {

namespace {
World session;
std::atomic<bool> scanPending{};
std::mutex initialWorldMutex;
claw::InitialWorldPolicy initialWorld;
claw::InitialWorldCheck initialWorldLastCheck{claw::InitialWorldCheck::disarmed};

// CommonLib 3.7 enumerates references; 9.1 enumerates nullable pointers.
RE::Actor* highActorPointer(RE::Actor* actor) { return actor; }
RE::Actor* highActorPointer(RE::Actor& actor) { return &actor; }

void scan() {
    std::lock_guard lock(actors().mutex);
    collectPins();
    if (!session.enabled) return;
    actors().checkRuntimeInstances();
    actors().coats.retryPendingRollbacks();
    prunePhysicsPopulation();
    actors().resolveBeastRace();
    if (!actors().beastRace()) { SKSE::log::error("WerewolfBeastRace unavailable; distribution disabled"); return; }
    std::set<RE::FormID> ids;
    if (auto* player = RE::PlayerCharacter::GetSingleton()) ids.insert(player->GetFormID());
    if (auto* processes = RE::ProcessLists::GetSingleton()) {
        processes->ForEachHighActor([&](auto&& value) {
            auto* actor = highActorPointer(value);
            if (actor && ids.size() < maxActors) ids.insert(actor->GetFormID());
            return RE::BSContainer::ForEachResult::kContinue;
        });
    }
    for (const auto& [id, state] : actors().all()) { (void)state; ids.insert(id); }
    for (const auto id : ids) {
        auto* actor = RE::TESForm::LookupByID<RE::Actor>(id);
        refreshActor(actor);
        observePhysics(actor);
        offerSourceBootstrap(actor);
    }
    offerPhysicsPopulation();
    collectPins();
}

void notifyLoaded(std::uint64_t token) {
    if (!session.tasks) return;
    session.tasks->AddTask([token] {
        if (!session.enabled || token != session.epoch) return;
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

claw::InitialWorldObservation initialWorldObservation(std::uint64_t token) {
    // Called only in an SKSE main task, outside actor-state/policy locks. UI
    // lookups may acquire engine locks and must not run under either mutex.
    claw::InitialWorldObservation result;
    result.epoch = token; result.vr = session.vr;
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
    if (!session.vr) return {};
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
        result = initialWorld.observe(observed, revision, !session.enabled && token == session.epoch);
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
        std::lock_guard stateLock(actors().mutex);
        std::lock_guard policyLock(initialWorldMutex);
        if (initialWorld.commit(refreshed, revision, !session.enabled && token == session.epoch)) {
            resetSession(SessionReset::newGame);
            session.enabled = true; activeEpoch = ++session.epoch;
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
    if (session.vr && !session.enabled) { std::lock_guard lock(initialWorldMutex); probe = initialWorld.pending(); }
    if (!session.tasks || (!session.enabled && !probe) || scanPending.exchange(true)) return;
    const auto token = session.epoch.load();
    session.tasks->AddTask([token] {
        auto activeToken = token;
        if (!session.enabled && token == session.epoch) if (const auto activated = tryInitialWorld(token)) activeToken = *activated;
        if (session.enabled && activeToken == session.epoch) scan();
        scanPending = false;
    });
}

void queueActor(RE::FormID id, bool force = false) {
    if (!id || !session.tasks) return;
    std::uint64_t token;
    {
        std::lock_guard lock(actors().mutex);
        token = session.epoch.load();
        actors().coats.invalidateSurfaceAudit(id);
        // Revoke the cached offer before Papyrus can write or acknowledge it
        // while a force refresh is still waiting for its main-task graph read.
        if (force) invalidatePhysics(id);
    }
    session.tasks->AddTask([id, force, token] {
        std::lock_guard lock(actors().mutex);
        if (!session.enabled || token != session.epoch) return;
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
                     public RE::BSTEventSink<RE::TESEquipEvent>,
                     public RE::BSTEventSink<RE::MenuOpenCloseEvent> {
public:
    RE::BSEventNotifyControl ProcessEvent(const RE::MenuOpenCloseEvent* event, RE::BSTEventSource<RE::MenuOpenCloseEvent>*) override {
        // Event payload -> pure history only. Engine readiness is read by the
        // existing timer's main task, never by this callback or the timer thread.
        if (session.vr && event && (event->menuName == "Main Menu" || event->menuName == "Loading Menu" || event->menuName == "RaceSex Menu")) {
            claw::InitialWorldStage stage;
            claw::InitialWorldDisarm reason;
            bool changed{};
            {
                std::lock_guard lock(initialWorldMutex);
                const auto revision = initialWorld.revision();
                const bool main = event->menuName == "Main Menu";
                if (event->menuName == "RaceSex Menu") {
                    if (!event->opening) { ++session.appearanceRevision; initialWorld.characterCreated(); }
                } else if (main && event->opening && initialWorld.returnToMain(session.enabled.load())) {
                    session.enabled = false;
                    ++session.epoch;
                } else {
                    initialWorld.menu(main ? claw::InitialWorldMenu::main : claw::InitialWorldMenu::loading, event->opening);
                }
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
    RE::BSEventNotifyControl ProcessEvent(const RE::TESEquipEvent* event, RE::BSTEventSource<RE::TESEquipEvent>*) override {
        if (session.vr && event && event->actor && event->actor->formID == 0x14 &&
            (event->baseObject == claw::stockContactForms.item || (event->baseObject & 0xFFFFFF) == claw::equippedContactItem)) {
            bool observed{};
            {
                std::lock_guard lock(actors().mutex);
                observed = invalidateEquippedPhysics(event->actor->formID, event->actor.get());
            }
            if (observed) queueActor(event->actor->formID);
        }
        return RE::BSEventNotifyControl::kContinue;
    }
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

void startWorkers() {
    // Both threads start after all module state exists. Join them before
    // static teardown, with the same worker-before-timer order as before.
    static std::jthread timer, physicsWorker;
    physicsWorker = startPhysicsWorker();
    timer = std::jthread([](std::stop_token stop) {
        if (session.vr) {
            using Clock = std::chrono::steady_clock;
            auto nextScan = Clock::now() + std::chrono::seconds(2);
            const auto period = physicsPosePeriod();
            auto nextPose = period.count() ? Clock::now() + period : Clock::time_point::max();
            while (!stop.stop_requested()) {
                const auto wake = std::min(nextScan, nextPose);
                // Bound the first tick after a new player rig, even during an ordinary idle scan.
                std::this_thread::sleep_until(std::min(wake, Clock::now() + std::chrono::milliseconds(playerRigActive() ? 16 : 200)));
                if (stop.stop_requested()) return;
                const auto now = Clock::now();
                queueRigTick();
                if (now >= nextPose) { nextPose = now + period; queuePhysicsPoseScan(); }
                if (now >= nextScan) { nextScan = now + std::chrono::seconds(2); queueScan(); }
            }
            return;
        }
        while (!stop.stop_requested()) { std::this_thread::sleep_for(std::chrono::seconds(2)); if (!stop.stop_requested()) queueScan(); }
    });
}
} // namespace

const World& currentWorld() noexcept { return session; }
void initializeWorld(const SKSE::TaskInterface* tasks, bool vr) {
    session.vr = vr;
    session.tasks = tasks;
}

void collectPins() {
    actors().collectActorPins();
    collectPlayerRig();
    collectPhysicsRoots();
}
// SKSE VR holds its queue lock while running tasks. Call without the state mutex.
void queuePinCollection() {
    if (session.tasks) session.tasks->AddTask([] { std::lock_guard lock(actors().mutex); collectPins(); });
}

void disarmInitialWorld(claw::InitialWorldDisarm reason, bool invalidateWorld) {
    bool changed{};
    {
        std::lock_guard lock(initialWorldMutex);
        changed = initialWorld.disarm(reason);
        if (invalidateWorld) { session.enabled = false; ++session.epoch; }
    }
    if (session.vr && changed) SKSE::log::info("CLAW initial VR world fallback disarmed: {}", claw::initialWorldName(reason));
}

// Caller holds the state mutex. Preload retires work but preserves actors until
// serialization. Only a new game (including the VR fallback) creates a namespace.
void resetSession(SessionReset reason) {
    actors().reset(reason);
    resetPhysics();
    resetSourcePopulation();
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
        event->type, event->dataLen, reinterpret_cast<std::uintptr_t>(event->data), session.epoch.load(), session.enabled.load());
    switch (event->type) {
    case Type::kPostPostLoad:
        exchangeProviders();
        if (session.vr) connectPlayerView();
        break;
    case Type::kPreLoadGame:
        {
            std::lock_guard lock(actors().mutex);
            resetSession(SessionReset::preLoad);
        }
        queuePinCollection();
        break;
    case Type::kDataLoaded:
        {
            std::lock_guard lock(actors().mutex);
            loadConfiguration();
        }
        if (auto* source = RE::ScriptEventSourceHolder::GetSingleton()) {
            source->AddEventSink<RE::TESObjectLoadedEvent>(&events);
            source->AddEventSink<RE::TESSwitchRaceCompleteEvent>(&events);
            if (session.vr && watchesEquipment()) source->AddEventSink<RE::TESEquipEvent>(&events);
            if (session.vr) watchPlayerTransformation(*source);
        }
        if (auto* source = SKSE::GetNiNodeUpdateEventSource()) source->AddEventSink(&events);
        if (auto* source = SKSE::GetModCallbackEventSource()) source->AddEventSink(&events);
        if (session.vr) {
            if (auto* ui = RE::UI::GetSingleton()) ui->AddEventSink<RE::MenuOpenCloseEvent>(&events);
            else SKSE::log::warn("CLAW initial VR world menu observation unavailable: UI missing at data-loaded");
            std::lock_guard lock(initialWorldMutex);
            SKSE::log::info("CLAW initial VR world fallback at data-loaded: stage={} disarm={}",
                claw::initialWorldName(initialWorld.stage()), claw::initialWorldName(initialWorld.disarmReason()));
        }
        startWorkers();
        break;
    case Type::kNewGame:
        {
            std::lock_guard lock(actors().mutex);
            resetSession(SessionReset::newGame);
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
                std::lock_guard lock(actors().mutex);
                session.enabled = true; activeEpoch = ++session.epoch;
            }
            SKSE::log::info("CLAW authoritative world activated: message={} epoch={}", event->type, activeEpoch);
            queueScan(); notifyLoaded(activeEpoch);
        }
        break;
    default: break;
    }
}

} // namespace claw::runtime
