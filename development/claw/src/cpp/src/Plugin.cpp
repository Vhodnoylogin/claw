#include "Runtime.h"
#include "claw/RuntimeSupport.h"
#include <spdlog/sinks/basic_file_sink.h>
#include <exception>
#include <memory>

#if !defined(ENABLE_SKYRIM_SE) || !defined(ENABLE_SKYRIM_AE) || !defined(ENABLE_SKYRIM_VR) || !defined(HAS_SKYRIM_MULTI_TARGETING)
#error All CLAW builds use the multi-target CommonLib SDK layout.
#endif

namespace {
// One binary uses CommonLib's runtime-selected relocations, virtual dispatch,
// object-layout accessors and Papyrus bindings. This explicit candidate list is
// a load boundary, not a claim that all listed engines passed game tests.
const claw::RuntimeTarget* runtimeTarget(const SKSE::QueryInterface* skse) {
    return skse ? claw::runtimeTargetFromQuery(skse->RuntimeVersion(), skse->SKSEVersion(), skse->IsEditor()) : nullptr;
}
} // namespace

extern "C" __declspec(dllexport) constinit SKSE::PluginVersionData SKSEPlugin_Version = [] {
    SKSE::PluginVersionData version;
    version.PluginVersion({CLAW_VERSION_MAJOR, CLAW_VERSION_MINOR, CLAW_VERSION_PATCH, 0});
    version.PluginName("CLAWDistribution");
    version.AuthorName("CLAW contributors");
    version.versionIndependenceEx = SKSE::PluginVersionData::kVersionIndependentEx_AddressLibraryV5;
    for (std::size_t index = 0; index < claw::runtimeTargets.size(); ++index)
        version.compatibleVersions[index] = claw::runtimeTargets[index].game.pack();
    // CommonLib selects both pre/post629 struct layouts. As in CommonLib's
    // StructCompatibility::Independent declaration, this bit means no fixed
    // incompatible layout assumption. SKSE minima differ by runtime below.
    version.versionIndependenceEx |= SKSE::PluginVersionData::kVersionIndependentEx_NoStructUse;
    version.MinimumRequiredXSEVersion({0, 0, 0, 0});
    return version;
}();

extern "C" __declspec(dllexport) bool SKSEPlugin_Query(const SKSE::QueryInterface* skse, SKSE::PluginInfo* info) {
    if (!info) return false;
    info->infoVersion = SKSE::PluginInfo::kVersion;
    info->name = "CLAWDistribution";
#ifdef CLAW_RUNTIME_VR
    info->version = SKSEPlugin_Version.pluginVersion;
#else
    info->version = 1;
#endif
    return runtimeTarget(skse) != nullptr;
}

extern "C" __declspec(dllexport) bool SKSEPlugin_Load(const SKSE::LoadInterface* skse) {
    const auto* target = runtimeTarget(skse);
    if (!target) return false;
    try {
        const auto directory = SKSE::log::log_directory();
        if (directory) {
            auto logger = std::make_shared<spdlog::logger>("CLAWDistribution",
                std::make_shared<spdlog::sinks::basic_file_sink_mt>((*directory / "CLAWDistribution.log").string(), true));
            spdlog::set_default_logger(std::move(logger)); spdlog::set_level(spdlog::level::info); spdlog::flush_on(spdlog::level::warn);
        }
        SKSE::Init(skse, {.log = false}); // Keep this plugin's existing logger.
        if (REL::Module::get().version() != target->game ||
            REL::Module::IsVR() != (target->family == claw::RuntimeFamily::vr) ||
            REL::Module::IsAE() != (target->family == claw::RuntimeFamily::ae) ||
            REL::Module::IsSE() != (target->family == claw::RuntimeFamily::se)) return false;
        SKSE::log::info("CLAW runtime {} / SKSE {:08X}", target->game.string(), skse->SKSEVersion());
        const auto* tasks = SKSE::GetTaskInterface();
        const auto* serial = SKSE::GetSerializationInterface();
        if (!tasks || !serial || !SKSE::GetPapyrusInterface() || !SKSE::GetMessagingInterface()) return false;
        claw::runtime::initializeWorld(tasks, target->family == claw::RuntimeFamily::vr);
        claw::runtime::registerSerialization(*serial);
        return SKSE::GetPapyrusInterface()->Register(claw::runtime::registerPapyrus) &&
               SKSE::GetMessagingInterface()->RegisterListener(claw::runtime::message);
    } catch (const std::exception&) { return false; }
}
