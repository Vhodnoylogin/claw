#pragma once

// Test build only. Read real wand nodes and provider callbacks independently
// from the proposed CLAW geometry. The provider does not identify a hand.
#include <chrono>
#include <iomanip>
#include <locale>
#include <sstream>

namespace claw::vr::testing {
inline auto stamp() {
    return std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}

class ContactEvents final : public RE::BSTEventSink<SKSE::ModCallbackEvent> {
    RE::BSEventNotifyControl ProcessEvent(const SKSE::ModCallbackEvent* event,
            RE::BSTEventSource<SKSE::ModCallbackEvent>*) override {
        if (!event || !event->sender) return RE::BSEventNotifyControl::kContinue;
        const std::string_view name(event->eventName.c_str(), event->eventName.length());
        if (name == "CBPCPlayerCollisionWithMaleEvent" || name == "CBPCPlayerCollisionWithFemaleEvent") {
            const std::string_view node(event->strArg.c_str(), event->strArg.length());
            if (node.starts_with("CLAWContact"))
                SKSE::log::info("CLAW CBPC event {} {} {} {} {}", stamp(), event->sender->GetFormID(),
                    name, node, event->numArg);
        }
        return RE::BSEventNotifyControl::kContinue;
    }
};

// Re-read world transforms of the pinned receiver leaves on the main task.
// A pose may already be stale by the time all Papyrus callbacks return.
template<class Graph, class Layout>
void receiverFrames(RE::FormID id, std::uint32_t token, RE::NiAVObject* root, const Graph& graph,
                    const Layout& layout) {
    if (!root || !token || graph.bones.size() != layout.frames.size()) return;
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(9) << stamp() << ' ' << id << ' ' << token;
    for (std::size_t i=0; i<layout.frames.size(); ++i) {
        if (!layout.frames[i].receiver()) continue;
        const auto& node = graph.bones[i];
        if (!node || node->name != layout.bones[i].data() || !reciprocalPoseRoute(node.get(), root)) return;
        const auto& w = node->world;
        out << ' ' << layout.bones[i];
        for (unsigned row=0; row<3; ++row)
            for (unsigned col=0; col<3; ++col)
                out << ' ' << w.rotate.entry[row][col] * w.scale;
        out << ' ' << w.translate.x << ' ' << w.translate.y << ' ' << w.translate.z << ' ' << w.scale;
    }
    SKSE::log::info("CLAW receivers {}", out.str());
}

inline void observe() {
    static ContactEvents events;
    static bool subscribed = false;
    if (!subscribed) {
        if (auto* source = SKSE::GetModCallbackEventSource()) {
            source->AddEventSink(&events);
            subscribed = true;
            SKSE::log::info("CLAW CBPC listener ready");
        }
    }
    auto* player = RE::PlayerCharacter::GetSingleton();
    if (!player || !player->Is3DLoaded()) return;
    const auto* vr = player->GetVRNodeData();
    if (!vr || !vr->LeftWandNode || !vr->RightWandNode || !vr->HmdNode) return;
    const auto center = [](const RE::NiAVObject& wand) {
        // Stock CBPCollisionConfig, SHA checked by the contact build.
        return wand.world * RE::NiPoint3(0.f, -6.f, -2.f);
    };
    const auto l = center(*vr->LeftWandNode), r = center(*vr->RightWandNode);
    const auto& hmd = vr->HmdNode->world;
    const auto h = hmd.translate;
    const auto& m = hmd.rotate.entry;
    const auto now = stamp();
    SKSE::log::info("CLAW HMD axes {} {} {} {} {} {} {} {} {} {}", now,
        m[0][0], m[1][0], m[2][0], m[0][1], m[1][1], m[2][1], m[0][2], m[1][2], m[2][2]);
    SKSE::log::info("CLAW wands {} {} {} {} {} {} {} {} {} {} {} {}",
        now, l.x, l.y, l.z, vr->LeftWandNode->world.scale,
        r.x, r.y, r.z, vr->RightWandNode->world.scale, h.x, h.y, h.z);
}
} // namespace claw::vr::testing
