#pragma once
#include "ActorRuntime.h"

namespace claw::runtime {

// Frame-local pins keep the sampled model alive across morph writes. The
// persistent VR graph and all its mutations stay private to VRPlayerRig.cpp.
struct PlayerView {
    std::optional<claw::VRBodyLease> lease;
    std::optional<TargetModelSample> model;
};
#ifdef CLAW_RUNTIME_SE
// A flat-screen player uses the ordinary actor model and never owns a VR lease.
inline void connectPlayerView() {}
inline PlayerView observePlayerBody(RE::Actor*, State&, bool) { return {}; }
inline void refreshPlayerRig(RE::Actor*, const State&, const PlayerView&, bool, bool, claw::Sex) {}
inline bool currentPlayerBody(RE::Actor*, const State&, const PlayerView& view, const TargetModelSample&) {
    return !view.lease;
}
inline void collectPlayerRig() {}
inline bool playerRigActive() { return false; }
inline void queueRigTick() {}
#else
void connectPlayerView();
PlayerView observePlayerBody(RE::Actor* actor, State& state, bool beast);
void refreshPlayerRig(RE::Actor* actor, const State& state, const PlayerView& view,
                      bool beast, bool bindingMismatch, claw::Sex desiredSex);
bool currentPlayerBody(RE::Actor* actor, const State& state, const PlayerView& view, const TargetModelSample& sample);
void collectPlayerRig();

// Timer thread: atomic flag and task submission only.
bool playerRigActive();
void queueRigTick();
#endif

} // namespace claw::runtime
