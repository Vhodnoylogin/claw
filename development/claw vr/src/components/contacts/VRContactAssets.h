#pragma once

#include "claw/PhysicsAliasAssets.h"
#include <string_view>

namespace claw::vr {
struct ContactAssetPin { const char* path; const char* digest; std::size_t size; };
inline constexpr ContactAssetPin pins[]{
#include "VRProviderPins.inc"
};

// The receiver builder checks the original XP32 nodes, transforms and Havok
// before emitting this pin. The posture adapter needs only the skeleton,
// even when the optional provider is absent.
inline bool matchesReceiverRig(BCRYPT_ALG_HANDLE hash) {
    for (const auto& pin : pins) {
        if (std::string_view(pin.path) == "Meshes/Actors/WerewolfBeast/Character Assets/skeleton.nif")
            return matchesPhysicsAliasFile(hash, std::filesystem::path("Data") / pin.path, pin.size, pin.digest);
    }
    return false;
}
} // namespace claw::vr
