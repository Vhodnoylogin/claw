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
    int apiMinor{-1};

    bool matches(int major, int minor, int patch, int bulletMajor, int bulletMinor, int bulletPatch) const
    {
        return skyrimBoneVtable && (apiMinor == 0 || apiMinor == 2) &&
               major == 2 && minor == apiMinor && patch == 0 &&
               bulletMajor == 3 && bulletMinor == 24 && bulletPatch == 0;
    }
};

struct BoneOwner {
    std::uintptr_t node{};
    std::uintptr_t skeleton{};
};

namespace detail {

struct ProviderPin {
    ImageDigest digest;
    std::uintptr_t skyrimBoneVtableRva;
    int apiMinor;
    std::string_view isa;
};

// Exact official 4.1.1 (API 2.0) and 4.2.0-beta.2 (API 2.2) PE/PDB pairs.
// The compatible vtable prefix uses only getVersionInfo and the PostStep listener.
// A different DLL requires its own layout and lifetime verification.
inline constexpr std::array providerPins{
    ProviderPin{{0x52, 0x90, 0xe2, 0xa8, 0xc3, 0xdd, 0xc4, 0xc1, 0x3f, 0xec, 0xfd, 0x08, 0x23, 0x4f, 0xf4, 0x55,
                 0xf5, 0x0c, 0x6a, 0x9c, 0xa4, 0x2d, 0xcd, 0x38, 0x1c, 0xde, 0x15, 0x86, 0x31, 0x44, 0x66, 0x72}, 0x2d7bb0, 0, "noavx"},
    ProviderPin{{0xff, 0x9c, 0x7f, 0x3f, 0x78, 0xec, 0xa1, 0x22, 0xac, 0x0a, 0xa9, 0xbd, 0x58, 0xa0, 0x62, 0x8d,
                 0x72, 0x00, 0x68, 0x5f, 0x86, 0xef, 0x63, 0xfb, 0xd1, 0x8b, 0xfe, 0x7f, 0x2c, 0x6d, 0x66, 0x7f}, 0x2d8be0, 0, "avx"},
    ProviderPin{{0xae, 0x2b, 0x3d, 0x38, 0xea, 0xce, 0x5e, 0x2e, 0x5f, 0xba, 0xd9, 0xaf, 0x6a, 0x30, 0x6e, 0x58,
                 0x34, 0x79, 0xb9, 0x28, 0x54, 0x43, 0xc2, 0xed, 0xde, 0x41, 0x1b, 0xeb, 0x88, 0x73, 0xeb, 0x6a}, 0x2d6c00, 0, "avx2"},
    ProviderPin{{0x67, 0x92, 0xc6, 0xbe, 0x05, 0x07, 0x0d, 0xbc, 0x44, 0xd7, 0xb2, 0x41, 0x91, 0x31, 0x3b, 0x3b,
                 0x83, 0xe7, 0x7d, 0xa9, 0xb2, 0x46, 0xff, 0x5d, 0x1d, 0x69, 0x4e, 0x76, 0xb3, 0x0a, 0xd4, 0x8e}, 0x2d5c00, 0, "avx512"},
    ProviderPin{{0x51, 0xea, 0x58, 0xb2, 0x56, 0x84, 0xa6, 0xe7, 0xca, 0x4b, 0xe1, 0x33, 0x5e, 0x9c, 0xfc, 0x58,
                 0x70, 0xef, 0x5f, 0xc3, 0x13, 0x05, 0xf7, 0x89, 0xf3, 0xbd, 0x72, 0xa7, 0x56, 0x1a, 0xe7, 0x13}, 0x2f1320, 2, "noavx"},
    ProviderPin{{0x7e, 0xf1, 0xea, 0xf3, 0x39, 0xea, 0x07, 0x21, 0x0a, 0xbb, 0xcb, 0x71, 0xd8, 0xbd, 0x13, 0x45,
                 0x70, 0xda, 0x4e, 0x44, 0xc6, 0x00, 0x06, 0x5d, 0x20, 0x7d, 0xfb, 0xdb, 0x44, 0x9d, 0x85, 0xc8}, 0x2f2380, 2, "avx"},
    ProviderPin{{0xe3, 0xbf, 0xd8, 0x2f, 0xf5, 0x33, 0x72, 0x9e, 0xab, 0x7e, 0x17, 0xab, 0xd2, 0xd4, 0x55, 0xcd,
                 0x14, 0xcf, 0x1b, 0x52, 0x25, 0x54, 0x1a, 0xef, 0x2f, 0x27, 0x6a, 0x5a, 0x93, 0xfb, 0xad, 0x86}, 0x2f1380, 2, "avx2"},
    ProviderPin{{0x59, 0x06, 0x3b, 0x11, 0xb8, 0xb4, 0x44, 0x5e, 0x13, 0x8f, 0x9d, 0x2e, 0xbf, 0x60, 0x60, 0x15,
                 0xef, 0x81, 0x31, 0xa8, 0xe6, 0x0a, 0x56, 0xeb, 0x3e, 0xd8, 0x08, 0x12, 0xd3, 0x0b, 0x2f, 0xc7}, 0x2ef380, 2, "avx512"}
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
        return ProviderLayout{vtable, pin.apiMinor};
    }
    return std::nullopt;
}

inline std::string_view providerVariant(const ImageDigest& digest)
{
    for (const auto& pin : detail::providerPins) {
        if (pin.digest == digest) return pin.isa;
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
