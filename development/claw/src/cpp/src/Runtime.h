#pragma once
#include "claw/WorldStartPolicy.h"
#include <SKSE/SKSE.h>
#include <atomic>
#include <cstdint>

namespace claw::runtime {

// Lifecycle is the only world writer. Callbacks can be disarmed even while
// they hold the actor mutex. Capture the epoch before posting work and recheck
// it on the main task before reading live objects.
struct World {
    const SKSE::TaskInterface* tasks{};
    bool vr{};
    std::atomic<bool> enabled{};
    std::atomic<std::uint64_t> epoch{}, appearanceRevision{};
};
const World& currentWorld() noexcept;

void initializeWorld(const SKSE::TaskInterface* tasks, bool vr);
void message(SKSE::MessagingInterface::Message* event);
bool registerPapyrus(RE::BSScript::IVirtualMachine* vm);
void registerSerialization(const SKSE::SerializationInterface& serial);

// Reset under the actor mutex. Disarm under the separate world policy lock.
enum class SessionReset { preLoad, serialization, newGame };
void resetSession(SessionReset reason);
void disarmInitialWorld(claw::InitialWorldDisarm reason, bool invalidateWorld = false);

// Only SKSE tasks may retire scene references. Never enqueue with the
// actor mutex held (SKSE VR can run the task under its queue lock).
void collectPins();
void queuePinCollection();

} // namespace claw::runtime
