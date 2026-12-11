#pragma once

#include <Windows.h>
#include <BulletDynamics/Dynamics/btRigidBody.h>

#include <array>
#include <cstdint>
#include <optional>
#include <string_view>

namespace claw::fsmp {

using ImageDigest = std::array<unsigned char, 32>;

struct ProviderLayout {
    std::uintptr_t skyrimBoneVtable{};
};

struct BoneOwner {
    std::uintptr_t node{};
    std::uintptr_t skeleton{};
};

namespace detail {

struct ProviderPin {
    ImageDigest digest;
    std::uintptr_t skyrimBoneVtableRva;
};

// Exact FSMP 4.1.1 release builds with independently matched PE/PDB identities.
// A different DLL requires its own layout and lifetime verification.
inline constexpr std::array providerPins{
    ProviderPin{{0x52, 0x90, 0xe2, 0xa8, 0xc3, 0xdd, 0xc4, 0xc1, 0x3f, 0xec, 0xfd, 0x08, 0x23, 0x4f, 0xf4, 0x55,
                 0xf5, 0x0c, 0x6a, 0x9c, 0xa4, 0x2d, 0xcd, 0x38, 0x1c, 0xde, 0x15, 0x86, 0x31, 0x44, 0x66, 0x72}, 0x2d7bb0},
    ProviderPin{{0xff, 0x9c, 0x7f, 0x3f, 0x78, 0xec, 0xa1, 0x22, 0xac, 0x0a, 0xa9, 0xbd, 0x58, 0xa0, 0x62, 0x8d,
                 0x72, 0x00, 0x68, 0x5f, 0x86, 0xef, 0x63, 0xfb, 0xd1, 0x8b, 0xfe, 0x7f, 0x2c, 0x6d, 0x66, 0x7f}, 0x2d8be0},
    ProviderPin{{0xae, 0x2b, 0x3d, 0x38, 0xea, 0xce, 0x5e, 0x2e, 0x5f, 0xba, 0xd9, 0xaf, 0x6a, 0x30, 0x6e, 0x58,
                 0x34, 0x79, 0xb9, 0x28, 0x54, 0x43, 0xc2, 0xed, 0xde, 0x41, 0x1b, 0xeb, 0x88, 0x73, 0xeb, 0x6a}, 0x2d6c00},
    ProviderPin{{0x67, 0x92, 0xc6, 0xbe, 0x05, 0x07, 0x0d, 0xbc, 0x44, 0xd7, 0xb2, 0x41, 0x91, 0x31, 0x3b, 0x3b,
                 0x83, 0xe7, 0x7d, 0xa9, 0xb2, 0x46, 0xff, 0x5d, 0x1d, 0x69, 0x4e, 0x76, 0xb3, 0x0a, 0xd4, 0x8e}, 0x2d5c00}
};

inline constexpr std::uintptr_t rigidBodyOffset = 0x30;
inline constexpr std::uintptr_t nodeOffset = 0x418;

inline bool readableRange(std::uintptr_t address, SIZE_T bytes, MEMORY_BASIC_INFORMATION& info)
{
    if (!address || VirtualQuery(reinterpret_cast<const void*>(address), &info, sizeof(info)) != sizeof(info) ||
        info.State != MEM_COMMIT || (info.Protect & PAGE_GUARD)) return false;

    switch (info.Protect & 0xFF) {
        case PAGE_READONLY:
        case PAGE_READWRITE:
        case PAGE_WRITECOPY:
        case PAGE_EXECUTE_READ:
        case PAGE_EXECUTE_READWRITE:
        case PAGE_EXECUTE_WRITECOPY:
            break;
        default:
            return false;
    }

    const auto base = reinterpret_cast<std::uintptr_t>(info.BaseAddress);
    return address >= base && bytes <= info.RegionSize && address - base <= info.RegionSize - bytes;
}

template<class T>
inline bool read(std::uintptr_t address, T& value)
{
    MEMORY_BASIC_INFORMATION info{};
    SIZE_T copied{};
    return readableRange(address, sizeof(T), info) &&
        ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void*>(address),
                          &value, sizeof(T), &copied) &&
        copied == sizeof(T);
}

inline std::optional<BoneOwner> decodeBone(std::uintptr_t body, std::uintptr_t user, const ProviderLayout& layout)
{
    static_assert(sizeof(std::uintptr_t) == 8 && sizeof(BoneOwner) == 16);
    if (!layout.skyrimBoneVtable || body < rigidBodyOffset || !user ||
        body - rigidBodyOffset != user || user > UINTPTR_MAX - nodeOffset) return std::nullopt;

    std::uintptr_t vtable{};
    if (!read(user, vtable) || vtable != layout.skyrimBoneVtable) return std::nullopt;

    BoneOwner owner{};
    if (!read(user + nodeOffset, owner) || !owner.node || !owner.skeleton) return std::nullopt;
    return owner;
}

} // namespace detail

// The caller already digested the actual loaded provider and owns its lifetime.
inline std::optional<ProviderLayout> providerLayout(HMODULE module, const ImageDigest& digest)
{
    const auto base = reinterpret_cast<std::uintptr_t>(module);
    if (!base) return std::nullopt;
    for (const auto& pin : detail::providerPins) {
        if (pin.digest != digest) continue;
        if (base > UINTPTR_MAX - pin.skyrimBoneVtableRva) return std::nullopt;

        const auto vtable = base + pin.skyrimBoneVtableRva;
        MEMORY_BASIC_INFORMATION info{};
        if (!detail::readableRange(vtable, 3 * sizeof(std::uintptr_t), info) ||
            info.AllocationBase != module || info.Type != MEM_IMAGE ||
            (info.Protect & 0xFF) != PAGE_READONLY) return std::nullopt;
        return ProviderLayout{vtable};
    }
    return std::nullopt;
}

inline std::string_view providerVariant(const ImageDigest& digest)
{
    constexpr std::array names{std::string_view{"noavx"}, std::string_view{"avx"},
                               std::string_view{"avx2"}, std::string_view{"avx512"}};
    for (std::size_t i = 0; i < names.size(); ++i) {
        if (detail::providerPins[i].digest == digest) return names[i];
    }
    return {};
}

// The body must be a current element of the public PostStep callback's object array.
// Results are equality tokens. Never dereference or retain provider objects across callbacks.
inline std::optional<BoneOwner> readBoneOwner(const btRigidBody& body, const ProviderLayout& layout)
{
    return detail::decodeBone(reinterpret_cast<std::uintptr_t>(&body),
                              reinterpret_cast<std::uintptr_t>(body.getUserPointer()), layout);
}

} // namespace claw::fsmp
