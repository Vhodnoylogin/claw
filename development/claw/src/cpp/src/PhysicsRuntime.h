#pragma once
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include <chrono>
#include <thread>

namespace claw::runtime {

struct State;
// All binding and graph operations below require the actor lock. Only the
// main task samples the model, touches providers or releases scene references.
void collectPhysicsRoots();
void resetPhysics();
void prunePhysicsPopulation();
void offerPhysicsPopulation();
bool observePhysicsContext(RE::Actor* actor, State& state);
void observePhysics(RE::Actor* actor, bool retryPose = false);
void invalidatePhysics(RE::FormID id);
void deferPhysicsTargetModel(RE::FormID id);
bool invalidateEquippedPhysics(RE::FormID id, const RE::TESObjectREFR* reference);

// The generated model and its feature macros are private to PhysicsRuntime.
bool watchesEquipment();
void watchPlayerTransformation(RE::ScriptEventSourceHolder& source);
std::chrono::milliseconds physicsPosePeriod(); // zero when pose scans are absent
std::jthread startPhysicsWorker();
void queuePhysicsPoseScan();
void registerPhysicsPapyrus(RE::BSScript::IVirtualMachine* vm);

} // namespace claw::runtime
