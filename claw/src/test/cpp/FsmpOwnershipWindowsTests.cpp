#include "FsmpOwnership.h"

#include <cstdio>
#include <cstring>

using claw::fsmp::BoneOwner;
using claw::fsmp::ProviderLayout;
using claw::fsmp::detail::decodeBone;

int main()
{
    // A compatible family name must not authorize the other family's API.
    unsigned stable{}, preview{};
    for (const auto& pin : claw::fsmp::detail::providerPins) {
        const ProviderLayout known{pin.skyrimBoneVtableRva, pin.apiMinor};
        if (pin.apiMinor == 0) ++stable;
        else if (pin.apiMinor == 2) ++preview;
        else return 3;
        if (!known.matches(2, pin.apiMinor, 0, 3, 24, 0) ||
            known.matches(2, 2 - pin.apiMinor, 0, 3, 24, 0) ||
            known.matches(2, pin.apiMinor, 1, 3, 24, 0) ||
            known.matches(2, pin.apiMinor, 0, 3, 25, 0) ||
            claw::fsmp::providerVariant(pin.digest) != pin.isa) return 4;
        for (auto i = 0U; i < pin.digest.size(); ++i) {
            auto changed = pin.digest;
            changed[i] ^= 1;
            if (!claw::fsmp::providerVariant(changed).empty()) return 5;
        }
    }
    if (stable != 4 || preview != 4 || ProviderLayout{0, 2}.matches(2, 2, 0, 3, 24, 0)) return 6;
    constexpr SIZE_T bytes = 4096;
    auto* const buffer = static_cast<unsigned char*>(
        VirtualAlloc(nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
    if (!buffer) return 1;

    const auto user = reinterpret_cast<std::uintptr_t>(buffer);
    const auto body = user + claw::fsmp::detail::rigidBodyOffset;
    constexpr ProviderLayout layout{0x1000};
    constexpr BoneOwner tokens{0x2000, 0x3000};
    std::memcpy(buffer, &layout.skyrimBoneVtable, sizeof(layout.skyrimBoneVtable));
    std::memcpy(buffer + claw::fsmp::detail::nodeOffset, &tokens, sizeof(tokens));

    const auto matched = decodeBone(body, user, layout);
    const bool rightTokens = matched && matched->node == tokens.node && matched->skeleton == tokens.skeleton;
    const bool wrongSelf = !decodeBone(body, user + 1, layout);
    const bool unknownType = !decodeBone(body, user, ProviderLayout{0x9999});
    const bool zeroVtable = !decodeBone(body, user, ProviderLayout{});
    const bool missingModule = !claw::fsmp::providerLayout(nullptr, {});
    const bool unknownDigest = !claw::fsmp::providerLayout(GetModuleHandleW(nullptr), {});
    const bool overflow = !decodeBone(
        UINTPTR_MAX, UINTPTR_MAX - claw::fsmp::detail::rigidBodyOffset, layout);

    constexpr BoneOwner missing{0x2000, 0};
    std::memcpy(buffer + claw::fsmp::detail::nodeOffset, &missing, sizeof(missing));
    const bool absentSkeleton = !decodeBone(body, user, layout);
    std::memcpy(buffer + claw::fsmp::detail::nodeOffset, &tokens, sizeof(tokens));

    DWORD previous{};
    const bool guardSet = VirtualProtect(buffer, bytes, PAGE_READWRITE | PAGE_GUARD, &previous);
    const bool guardRejected = guardSet && !decodeBone(body, user, layout);
    MEMORY_BASIC_INFORMATION info{};
    const bool guardIntact = VirtualQuery(buffer, &info, sizeof(info)) == sizeof(info) && (info.Protect & PAGE_GUARD);
    const bool released = VirtualFree(buffer, 0, MEM_RELEASE);
    const bool releasedRejected = released && !decodeBone(body, user, layout);

    if (!rightTokens || !wrongSelf || !unknownType || !zeroVtable || !missingModule || !unknownDigest ||
        !overflow || !absentSkeleton || !guardRejected || !guardIntact || !releasedRejected) return 2;
    std::puts("owner decoder: exact token pair accepted, nine negative controls rejected, guard page preserved");
}
