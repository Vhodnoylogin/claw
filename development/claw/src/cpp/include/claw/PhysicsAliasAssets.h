#pragma once

#include "claw/PhysicsAliasAdmission.h"

#include <algorithm>
#include <array>
#include <filesystem>
#include <fstream>
#include <string_view>
#include <Windows.h>
#include <bcrypt.h>

#pragma comment(lib, "bcrypt.lib")

namespace claw {

inline bool matchesPhysicsAliasFile(BCRYPT_ALG_HANDLE provider, const std::filesystem::path& path,
        std::size_t bytes, std::string_view expected) {
    constexpr std::size_t digestSize = 32, maxAssetBytes = 18 * 1024 * 1024;
    if (!provider || !bytes || bytes > maxAssetBytes || expected.size() != 2 * digestSize) return false;
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    if (!file || file.tellg() != static_cast<std::streamoff>(bytes) || !file.seekg(0)) return false;
    struct Hash {
        BCRYPT_HASH_HANDLE value{};
        ~Hash() { if (value) BCryptDestroyHash(value); }
    } hash;
    if (BCryptCreateHash(provider, &hash.value, nullptr, 0, nullptr, 0, 0) < 0) return false;
    std::array<unsigned char, 32 * 1024> block;
    for (auto remaining = bytes; remaining;) {
        const auto count = (std::min)(remaining, block.size());
        if (!file.read(reinterpret_cast<char*>(block.data()), static_cast<std::streamsize>(count)) ||
            BCryptHashData(hash.value, block.data(), static_cast<ULONG>(count), 0) < 0) return false;
        remaining -= count;
    }
    // Hash the exact byte span and reject any trailing bytes.
    if (file.peek() != std::char_traits<char>::eof() || file.bad()) return false;
    std::array<unsigned char, digestSize> actual;
    if (BCryptFinishHash(hash.value, actual.data(), static_cast<ULONG>(actual.size()), 0) < 0) return false;
    constexpr std::string_view hex = "0123456789abcdef";
    for (std::size_t i = 0; i < actual.size(); ++i)
        if (expected[2 * i] != hex[actual[i] >> 4] || expected[2 * i + 1] != hex[actual[i] & 0x0f]) return false;
    return true;
}

struct PhysicsAliasAssetReadback {
    PhysicsAliasAssetPins verified;
    std::string_view failure;
};

inline PhysicsAliasAssetReadback validateLoosePhysicsAliasAssets(const std::filesystem::path& data, bool female) {
    struct Provider {
        BCRYPT_ALG_HANDLE value{};
        ~Provider() { if (value) BCryptCloseAlgorithmProvider(value, 0); }
    } provider;
    if (BCryptOpenAlgorithmProvider(&provider.value, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0)
        return {{}, "SHA-256 provider"};
    constexpr std::string_view root = "meshes/actors/werewolfbeast/claw/firstperson";
    const auto alias = data / root / (female ? "female" : "male");
    const auto nifBytes = female ? 8902916U : 8976844U;
    const auto triBytes = female ? 3414163U : 3325481U;
    const auto expected = playerAliasContactPins(female);
    if (!matchesPhysicsAliasFile(provider.value, alias / "body_0.nif", nifBytes, expected.lowNif))
        return {{}, "Body_0.nif"};
    if (!matchesPhysicsAliasFile(provider.value, alias / "body_1.nif", nifBytes, expected.highNif))
        return {{}, "Body_1.nif"};
    if (!matchesPhysicsAliasFile(provider.value,
            data / "meshes/actors/character/character assets/1stperson_werewolf_hands.nif", 17871914U, expected.legacyNif))
        return {{}, "1stperson_werewolf_hands.nif"};
    if (!matchesPhysicsAliasFile(provider.value, alias / "body.tri", triBytes, expected.tri))
        return {{}, "Body.tri"};
    return {expected, {}};
}

// Probe each sex once, including failures. Changing installed files requires a restart.
inline const PhysicsAliasAssetReadback& playerBodyAssets(bool female) {
    const auto read = [](bool sex) {
        try { return validateLoosePhysicsAliasAssets("Data", sex); }
        catch (const std::filesystem::filesystem_error&) { return PhysicsAliasAssetReadback{{}, "Data path"}; }
    };
    if (female) {
        static const auto result = read(true);
        return result;
    }
    static const auto result = read(false);
    return result;
}

} // namespace claw
