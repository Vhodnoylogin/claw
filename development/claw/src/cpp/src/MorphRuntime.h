#pragma once
#include "claw/Morphs.h"
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>

namespace claw {
class Catalog;
class MorphProfileCatalog;
struct MorphLink;
struct HumanTraits;
}

namespace claw::runtime {

struct State;
void exchangeProviders();
void loadConfiguration();
void resetSourcePopulation();
void registerSourcePapyrus(RE::BSScript::IVirtualMachine* vm, const char* script);

// Catalogs are read under the actor lock. Only the data-loaded handler writes.
const claw::Catalog& presets();
const claw::MorphProfileCatalog& profiles();

// Main-task access to SKEE. Physics consumes aggregate values, never a
// recomputation from individual keys. Apply also invalidates the coat audit.
bool morphProviderAvailable();
float effectiveMorph(RE::Actor* actor, const char* name);
void applyObservedMorphs(RE::Actor* actor);

bool adoptDefaults(RE::Actor* actor, RE::FormID id, State& state);
void captureSources(RE::Actor* actor, claw::MorphLink& link, claw::Sex boundSex, claw::HumanTraits& humanTraits);
void refreshActor(RE::Actor* actor, bool force = false);
void offerSourceBootstrap(RE::Actor* actor);

} // namespace claw::runtime
