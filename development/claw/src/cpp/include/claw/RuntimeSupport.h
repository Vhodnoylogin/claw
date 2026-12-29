#pragma once
#include <SKSE/SKSE.h>
#include <cstdint>
#include <string_view>

#if !defined(ENABLE_SKYRIM_SE) || !defined(ENABLE_SKYRIM_AE) || !defined(ENABLE_SKYRIM_VR) || !defined(HAS_SKYRIM_MULTI_TARGETING)
#error All CLAW builds use the multi-target CommonLib SDK layout.
#endif

namespace claw {
// Exported as CLAWPlugin_Edition for the packer. SE includes AE and GOG.
enum class Edition : std::uint32_t { se = 1, vr = 2, universal = 3 };

constexpr SKSE::PluginVersionData pluginVersion(std::string_view name, REL::Version number) {
    SKSE::PluginVersionData version{};
    version.PluginVersion(number);
    version.PluginName(name);
    version.AuthorName("CLAW contributors");
    version.UsesAddressLibrary();
    version.UsesNoStructs();  // CommonLib selects both sides of the 1.6.629 layout change.
    return version;
}

// Query runs before CommonLib initializes. Mirror Module::load_version's VR
// family split. The low nibble is a subtype, shared by SKSEVR and flat GOG.
constexpr bool isVR(REL::Version game) {
    return game.minor() == SKSE::RUNTIME_LATEST_VR.minor();
}

inline bool acceptsQuery(const SKSE::QueryInterface* host, Edition target) {
    if (!host || host->IsEditor()) return false;
    const auto game = host->RuntimeVersion();
    if (!game.major()) return false;
    // VR accepts the canonical file version and MAKE_EXE_VR_VERSION.
    if (isVR(game)) return game.build() <= 1 && target != Edition::se;
    // Early SKSEVR also used subtype 1 before CommonLib's VR family.
    // Its relocations cannot be served by the SDK's flat path.
    if (game.build() == 1 && game.minor() < SKSE::RUNTIME_LATEST_VR.minor()) return false;
    // Flat SKSE encodes Bethesda, GOG and Epic as 0, 1 and 2.
    return game.build() <= 2 && target != Edition::vr;
}

inline bool acceptsLoad(const SKSE::LoadInterface* host, Edition target) {
    if (!acceptsQuery(host, target)) return false;
    // CommonLib calls these unconditionally in SKSE::Init.
    const auto* api = reinterpret_cast<const SKSE::Impl::SKSEInterface*>(host);
    if (!api->QueryInterface || !api->GetPluginHandle || !api->GetReleaseIndex) return false;
    return isVR(host->RuntimeVersion()) ? REL::Module::IsVR() : REL::Module::IsSE() || REL::Module::IsAE();
}
} // namespace claw
