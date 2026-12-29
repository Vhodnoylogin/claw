#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include <REX/W32/KERNEL32.h>
#include "claw/RuntimeSupport.h"
#include <algorithm>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace {
void require(bool value, const char* message) {
    if (!value) throw std::runtime_error(message);
}

using Query = bool (*)(const SKSE::QueryInterface*, SKSE::PluginInfo*);
using Load = bool (*)(const SKSE::LoadInterface*);

// Exercise the SDK's versioned and VR-specific accessor paths on test data.
// No game objects or external function addresses are fabricated.
void checkLayouts() {
    struct Fields { unsigned first = 11, second = 22; } fields;
    constexpr auto first = offsetof(Fields, first), second = offsetof(Fields, second);
    const auto simulate = [&](REL::Version game, unsigned id, unsigned member) {
        require(REL::Module::mock(game), "cannot prepare SDK test runtime");
        require(REL::RelocationID(1, 2, 3).id() == id, "relocation family");
        require(REL::RelocateMemberIfNewer<unsigned>(SKSE::RUNTIME_SSE_1_6_629, &fields, first, second)
                == member, "pre/post-629 layout");
        require(REL::RelocateMember<unsigned>(&fields, first, second) == (id == 3 ? 22 : 11), "VR layout");
        SKSE::Impl::SKSEInterface api{};
        api.QueryInterface = [](std::uint32_t) -> void* { return nullptr; };
        api.GetPluginHandle = [] { return 1U; };
        api.GetReleaseIndex = [] { return 0U; };
        const auto* host = reinterpret_cast<const SKSE::LoadInterface*>(&api);
        for (auto packed : {0x010400F1U, 0x010649B1U}) {
            api.runtimeVersion = packed;
            const bool vr = packed == 0x010400F1U;
            require(claw::acceptsLoad(host, claw::Edition::universal) == (vr == (id == 3)), "host/module mismatch");
            require(!claw::acceptsLoad(host, vr ? claw::Edition::se : claw::Edition::vr), "wrong DLL family");
        }
        api.runtimeVersion = id == 3 ? 0x010400F1U : game.pack();
        const auto missing = [&](auto member) {
            auto incomplete = api;
            incomplete.*member = nullptr;
            require(!claw::acceptsLoad(reinterpret_cast<const SKSE::LoadInterface*>(&incomplete),
                                       claw::Edition::universal), "missing CommonLib callback");
        };
        missing(&SKSE::Impl::SKSEInterface::QueryInterface);
        missing(&SKSE::Impl::SKSEInterface::GetPluginHandle);
        missing(&SKSE::Impl::SKSEInterface::GetReleaseIndex);
    };
    simulate({1, 5, 97, 0}, 1, 11);
    simulate({1, 6, 353, 0}, 2, 11);
    simulate({1, 6, 629, 0}, 2, 22);
    simulate({1, 6, 1130, 0}, 2, 22);
    simulate({1, 7, 104, 0}, 2, 22);
    simulate({1, 4, 15, 0}, 3, 11);
    REL::Module::reset();
}

void check(REX::W32::HMODULE dll, bool reader) {
    const auto symbol = [dll](const char* name) {
        auto* address = REX::W32::GetProcAddress(dll, name);
        require(address != nullptr, name);
        return address;
    };
    const auto query = reinterpret_cast<Query>(symbol("SKSEPlugin_Query"));
    const auto load = reinterpret_cast<Load>(symbol("SKSEPlugin_Load"));
    const auto& version = *static_cast<const SKSE::PluginVersionData*>(symbol("SKSEPlugin_Version"));
    const auto edition = *static_cast<const std::uint32_t*>(symbol("CLAWPlugin_Edition"));
#if defined(CLAW_RUNTIME_SE)
    constexpr unsigned expected = 1;
#elif defined(CLAW_RUNTIME_VR)
    constexpr unsigned expected = 2;
#else
    constexpr unsigned expected = 3;
#endif
    require(edition == (reader ? 1 : expected), "wrong edition marker");
    require(version.dataVersion == 1 && version.GetPluginName() ==
        (reader ? "CLAWStockFsmpMatrixReader" : "CLAWDistribution"), "plugin identity changed");
    require(version.pluginVersion == (reader ? 4U << 4 : REL::Version{
        CLAW_VERSION_MAJOR, CLAW_VERSION_MINOR, CLAW_VERSION_PATCH, 0}.pack()), "plugin version");
    require(version.versionIndependenceEx == 3 && version.versionIndependence == 1, "Address Library/layout metadata");
    require(version.xseMinimum == 0 && std::ranges::all_of(version.compatibleVersions,
        [](auto v) { return v == 0; }), "unexpected runtime or SKSE pin");

    SKSE::PluginInfo info{};
    SKSE::Impl::SKSEInterface api{};
    const auto* host = reinterpret_cast<const SKSE::LoadInterface*>(&api);
    require(!query(nullptr, &info) && !load(nullptr), "null host");
    const auto probe = [&](std::uint32_t game, bool accepted) {
        api.runtimeVersion = game;
        for (auto skse : {0x020000B0U, 0x020000C0U, 0x02030010U}) {
            api.skseVersion = skse;
            info = {};
            require(!query(host, nullptr), "null output");
            require(query(host, &info) == accepted, "edition/subtype or SKSE gate");
            if (accepted) {
                require(info.infoVersion == 1 && info.name && info.name == version.GetPluginName(), "Query identity");
                require(info.version == (reader ? 4 : edition == 2 ? version.pluginVersion : 1), "legacy Query version");
            }
            // Never try to initialize the game in this process.
            require(!load(host), "missing host functions");
            api.isEditor = 1;
            require(!query(host, &info) && !load(host), "Creation Kit");
            api.isEditor = 0;
        }
    };
    for (auto game : {0x01050610U, 0x01061610U, 0x01062800U, 0x01062931U, 0x01062A62U,
                      0x010646A0U, 0x01064920U, 0x010649B1U, 0x01070680U, 0x01070690U})
        probe(game, edition != 2); // Includes 1.6.353, 1.6.1130, GOG, Epic and an unlisted patch.
    for (auto game : {0x010400F0U, 0x010400F1U, 0x01040101U})
        probe(game, edition != 1); // Canonical VR, actual SKSEVR subtype and another patch.
    // SKSEVR 1.3.59/64 use subtype 1 but predate the SDK's VR family.
    for (auto game : {0U, 0x010303B1U, 0x01030401U, 0x010400F2U, 0x0106492FU}) probe(game, false);
}
} // namespace

int wmain(int argc, wchar_t** argv) {
    try {
        const bool reader = argc == 3 && std::wstring_view(argv[2]) == L"--reader";
        require(argc == 2 || reader, "usage: claw-runtime-tests <DLL> [--reader]");
        checkLayouts();
        const auto dll = REX::W32::LoadLibraryW(argv[1]);
        require(dll != nullptr, "cannot load plugin DLL");
        check(dll, reader);
        require(REX::W32::FreeLibrary(dll), "cannot unload plugin DLL");
        std::cout << "Real DLL metadata, synthetic Query and negative Load passed\n";
        return 0;
    } catch (const std::exception& error) { std::cerr << error.what() << '\n'; return 1; }
}
