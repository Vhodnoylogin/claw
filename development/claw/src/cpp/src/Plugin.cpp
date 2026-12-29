#include "Runtime.h"
#include "claw/RuntimeSupport.h"
#include <spdlog/sinks/basic_file_sink.h>
#include <exception>
#include <memory>

#if defined(CLAW_RUNTIME_SE)
SKSE_EXPORT constexpr auto CLAWPlugin_Edition = claw::Edition::se;
#elif defined(CLAW_RUNTIME_VR)
SKSE_EXPORT constexpr auto CLAWPlugin_Edition = claw::Edition::vr;
#elif defined(CLAW_RUNTIME_UNIVERSAL)
SKSE_EXPORT constexpr auto CLAWPlugin_Edition = claw::Edition::universal;
#else
#error Missing CLAW runtime selection.
#endif

SKSE_PLUGIN_VERSION = claw::pluginVersion("CLAWDistribution",
    {CLAW_VERSION_MAJOR, CLAW_VERSION_MINOR, CLAW_VERSION_PATCH, 0});

SKSE_PLUGIN_QUERY(const SKSE::QueryInterface* skse, SKSE::PluginInfo* info) {
    if (!info || !claw::acceptsQuery(skse, CLAWPlugin_Edition)) return false;
    info->infoVersion = SKSE::PluginInfo::kVersion;
    info->name = SKSEPlugin_Version.pluginName;
    info->version = CLAWPlugin_Edition == claw::Edition::vr ? SKSEPlugin_Version.pluginVersion : 1;
    return true;
}

SKSE_PLUGIN_LOAD(const SKSE::LoadInterface* skse) {
    if (!claw::acceptsLoad(skse, CLAWPlugin_Edition)) return false;
    try {
        const auto directory = SKSE::log::log_directory();
        if (directory) {
            auto logger = std::make_shared<spdlog::logger>("CLAWDistribution",
                std::make_shared<spdlog::sinks::basic_file_sink_mt>((*directory / "CLAWDistribution.log").string(), true));
            spdlog::set_default_logger(std::move(logger)); spdlog::set_level(spdlog::level::info); spdlog::flush_on(spdlog::level::warn);
        }
        SKSE::Init(skse, {.log = false}); // Keep this plugin's existing logger.
        SKSE::log::info("CLAW runtime {} / SKSE {:08X}", REL::Module::get().version().string(), skse->SKSEVersion());
        const auto* tasks = SKSE::GetTaskInterface();
        const auto* serial = SKSE::GetSerializationInterface();
        const auto* papyrus = SKSE::GetPapyrusInterface();
        const auto* messages = SKSE::GetMessagingInterface();
        if (!tasks || !serial || !papyrus || !messages) return false;
        claw::runtime::initializeWorld(tasks, REL::Module::IsVR());
        claw::runtime::registerSerialization(*serial);
        return papyrus->Register(claw::runtime::registerPapyrus) &&
               messages->RegisterListener(claw::runtime::message);
    } catch (const std::exception&) { return false; }
}
