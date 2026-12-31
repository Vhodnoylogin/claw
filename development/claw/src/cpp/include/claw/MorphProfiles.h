#pragma once
#include "claw/MorphLink.h"
#include "claw/MatrixXml.h"
#include <filesystem>
#include <optional>

namespace claw {
inline constexpr auto morphProfilesRelativePath = "SKSE/Plugins/CLAW/MorphLinks.xml";

// Character creation may publish the initial Nord before the player picks a sex.
// Only a transient, unused automatic default belongs to this selection window.
// Loaded and manually bound matrices never carry adoptedDefault.
constexpr bool mayReselectPlayerDefault(bool player, bool human, bool adoptedDefault,
        Sex bound, Sex current, bool used, bool pending) {
    return player && human && adoptedDefault && bound != current && !used && !pending;
}

struct MorphFamilyProfile {
    std::string id, sourceFamily, sourceVersion, calibration;
    Sex sex{};
    MorphLink link;
};

// Explicit resource-family bindings, never independent werewolf presets.
// The v1 generated interchange uses printable ASCII identifiers and decimal
// numbers. XML entities/declarations are intentionally outside that format.
class MorphProfileCatalog {
    static constexpr std::size_t byteLimit = 1024 * 1024;
    static constexpr auto invalidXml = "Expected generated ASCII family XML without entities/declarations";
public:
    bool loadFile(const std::filesystem::path& path) {
        constexpr config::XmlReadErrors errors{
            "Morph family file unavailable or exceeds 1 MiB", "Morph family file is unreadable",
            "Morph family read failed", invalidXml};
        try { return load(config::readXml(path, byteLimit, errors), path); }
        catch (const std::invalid_argument& e) { return fail(e.what()); }
    }

    bool loadXml(std::string_view xml) { return load(xml, {}); }

private:
    bool load(std::string_view xml, const std::filesystem::path& index) {
        clear();
        if (!config::bounded(xml, byteLimit)) return fail(invalidXml);
        if (!config::printable(xml, config::Text::ascii))
            return fail("Family interchange must contain printable ASCII");
        pugi::xml_document document;
        if (!document.load_buffer(xml.data(), xml.size(), pugi::parse_default, pugi::encoding_utf8))
            return fail("Malformed family XML");
        const auto root = document.document_element();
        const std::string_view schema = root.attribute("schemaVersion").value();
        if (std::string_view(root.name()) != "MorphLinkProfiles" ||
            !config::attributes(root, {"schemaVersion"}) || (schema != "1" && (schema != "2" || index.empty())))
            return fail("Unknown family document/schema");
        std::size_t roots{};
        for (const auto node : document.children()) if (node.type() == pugi::node_element) ++roots;
        if (roots != 1) return fail("Family file must contain one root");
        config::MatrixParts parts(index, "morph-", byteLimit - xml.size());
        std::map<std::string, MorphFamilyProfile, std::less<>> staged;
        std::map<Sex, std::string> defaults;
        for (const auto node : root.children()) {
            if (node.type() == pugi::node_element && std::string_view(node.name()) == "Defaults") {
                if (!defaults.empty() || !config::attributes(node, {"male", "female"}) || node.first_child())
                    return fail("Duplicate or malformed explicit resource defaults");
                const std::string male = node.attribute("male").value(), female = node.attribute("female").value();
                if (male.empty() && female.empty()) return fail("Empty resource default declaration");
                defaults.emplace(Sex::male, male); defaults.emplace(Sex::female, female);
                continue;
            }
            if (node.type() != pugi::node_element || std::string_view(node.name()) != "Profile" ||
                !config::attributes(node, {"id", "family", "version", "sex", "calibration"}))
                return fail("Unexpected family node/attribute");
            MorphFamilyProfile profile;
            profile.id = node.attribute("id").value();
            profile.sourceFamily = node.attribute("family").value();
            profile.sourceVersion = node.attribute("version").value();
            profile.calibration = node.attribute("calibration").value();
            for (const auto* value : {&profile.id, &profile.sourceFamily, &profile.sourceVersion, &profile.calibration})
                if (!profileIdentifier(*value)) return fail("Invalid family metadata");
            const std::string_view sex = node.attribute("sex").value();
            if (sex != "male" && sex != "female") return fail("Invalid family sex");
            profile.sex = sex == "male" ? Sex::male : Sex::female;
            profile.link.profile = profile.id;
            try {
                profile.link.rules = parts.rules(node, schema == "2");
            } catch (const std::invalid_argument& e) { return fail(profile.id + ": " + e.what()); }
            std::string reason;
            if (!profile.link.canonicalize(profile.sex, &reason)) return fail("Family mapping violates MorphLink contract: " + reason);
            const auto key = profile.id;
            if (!staged.emplace(key, std::move(profile)).second || staged.size() > 64)
                return fail("Duplicate family id or excessive catalog");
        }
        if (staged.empty()) return fail("Empty family catalog");
        for (const auto& [sex, id] : defaults) {
            if (id.empty()) continue;
            const auto profile = staged.find(id);
            if (profile == staged.end() || profile->second.sex != sex)
                return fail("Resource default references an absent or wrong-sex family");
        }
        profiles_ = std::move(staged);
        defaults_ = std::move(defaults);
        return true;
    }

public:
    const MorphFamilyProfile* find(std::string_view id, std::optional<Sex> sex = {}) const {
        if (!valid()) return nullptr;
        const auto found = profiles_.find(id);
        return found != profiles_.end() && (!sex || found->second.sex == *sex) ? &found->second : nullptr;
    }
    std::vector<std::string> names(Sex sex) const {
        std::vector<std::string> result;
        if (valid()) for (const auto& [name, profile] : profiles_) if (profile.sex == sex) result.push_back(name);
        return result;
    }
    const MorphFamilyProfile* defaultFor(Sex sex) const {
        const auto id = defaults_.find(sex);
        return id == defaults_.end() || id->second.empty() ? nullptr : find(id->second, sex);
    }
    void clear() { profiles_.clear(); defaults_.clear(); error_.clear(); }
    bool valid() const { return error_.empty() && !profiles_.empty(); }
    const std::string& error() const { return error_; }
private:
    std::map<std::string, MorphFamilyProfile, std::less<>> profiles_;
    std::map<Sex, std::string> defaults_;
    std::string error_;
    bool fail(std::string reason) { profiles_.clear(); defaults_.clear(); error_ = std::move(reason); return false; }
};
}
