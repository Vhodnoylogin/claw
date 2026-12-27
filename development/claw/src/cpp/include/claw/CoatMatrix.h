#pragma once

#include "claw/ColourMath.h"
#include "claw/MatrixXml.h"
#include <set>
#include <utility>

namespace claw::appearance {
inline constexpr auto coatMatrixRelativePath = "SKSE/Plugins/CLAW/CoatMatrix.xml";

inline CoatValues coatInputs(const Colours& colours, std::uint64_t seed) {
    const float unitSeed = static_cast<float>(seed >> 40) / 16777215.F;
    const bool skinOnly = colours.hasSkin && !colours.hasHair;
    const bool hairOnly = colours.hasHair && !colours.hasSkin;
    const bool both = colours.hasSkin && colours.hasHair;
    return {
        {"hair.red", colours.hasHair ? colours.hair[0] : 0.F},
        {"hair.green", colours.hasHair ? colours.hair[1] : 0.F},
        {"hair.blue", colours.hasHair ? colours.hair[2] : 0.F},
        {"hair.chroma", colours.hasHair ? std::ranges::max(colours.hair) - std::ranges::min(colours.hair) : 0.F},
        {"skin.red", colours.hasSkin ? colours.skin[0] : 0.F},
        {"skin.green", colours.hasSkin ? colours.skin[1] : 0.F},
        {"skin.blue", colours.hasSkin ? colours.skin[2] : 0.F},
        {"skin.withoutHair.red", skinOnly ? colours.skin[0] : 0.F},
        {"skin.withoutHair.green", skinOnly ? colours.skin[1] : 0.F},
        {"skin.withoutHair.blue", skinOnly ? colours.skin[2] : 0.F},
        {"skin.withHair.red", both ? colours.skin[0] : 0.F},
        {"skin.withHair.green", both ? colours.skin[1] : 0.F},
        {"skin.withHair.blue", both ? colours.skin[2] : 0.F},
        {"hair.withSkin.red", both ? colours.hair[0] : 0.F},
        {"hair.withSkin.green", both ? colours.hair[1] : 0.F},
        {"hair.withSkin.blue", both ? colours.hair[2] : 0.F},
        {"hair.withoutSkin.red", hairOnly ? colours.hair[0] : 0.F},
        {"hair.withoutSkin.green", hairOnly ? colours.hair[1] : 0.F},
        {"hair.withoutSkin.blue", hairOnly ? colours.hair[2] : 0.F},
        {"colour.available", colours.hasSkin || colours.hasHair ? 1.F : 0.F},
        {"seed", unitSeed},
        {"seed.withHair", colours.hasHair ? unitSeed : 0.F},
        {"seed.withHairAndSkin", both ? unitSeed : 0.F},
        {"seed.withHairWithoutSkin", hairOnly ? unitSeed : 0.F},
        {"seed.withoutHair", colours.hasHair ? 0.F : unitSeed},
        {"seed.withoutHairWithSkin", skinOnly ? unitSeed : 0.F},
        {"seed.withoutHairWithoutSkin", !colours.hasHair && !colours.hasSkin ? unitSeed : 0.F}
    };
}

class CoatMatrix {
    static constexpr std::size_t byteLimit = 65536;
public:
    static CoatMatrix loadFile(const std::filesystem::path& path) {
        return load(config::readXml(path, byteLimit), path);
    }
    static CoatMatrix parse(std::string_view xml) { return load(xml, {}); }

private:
    static CoatMatrix load(std::string_view xml, const std::filesystem::path& index) {
        pugi::xml_document document;
        if (!document.load_buffer(xml.data(), xml.size(), pugi::parse_default, pugi::encoding_utf8))
            throw std::invalid_argument("Malformed coat matrix");
        const auto root = document.document_element();
        const std::string_view schema = root.attribute("schemaVersion").value();
        if (std::string_view(root.name()) != "CoatMatrix" || root.next_sibling() ||
            (schema != "1" && (schema != "2" || index.empty() || !config::bounded(xml, byteLimit) ||
                               !config::printable(xml, config::Text::ascii))) ||
            !config::attributes(root, {"schemaVersion"}))
            throw std::invalid_argument("Unsupported coat matrix schema");
        config::MatrixParts parts(index, "coat-", schema == "2" ? byteLimit - xml.size() : 0);
        const auto sources = coatInputs({}, 0);
        std::vector<MorphLinkRule> rules;
        std::set<std::pair<std::string, std::string>> edges;
        std::map<std::string, float> caps;
        for (auto& rule : parts.rules(root, schema == "2")) {
            if (!morphRuleWellFormed(rule) || (!rule.constant() && !sources.contains(rule.source)))
                throw std::invalid_argument("Unknown coat matrix input or invalid rule");
            if (!rule.active()) continue;
            if (!edges.emplace(rule.source, rule.target).second)
                throw std::invalid_argument("Duplicate coat matrix edge");
            const auto [it, added] = caps.emplace(rule.target, rule.cap);
            if (it->second != rule.cap || caps.size() > CLAW_MATRIX_MAX_TARGETS ||
                rules.size() >= CLAW_MATRIX_MAX_RULES)
                throw std::invalid_argument("Invalid coat matrix dimensions or target cap");
            rules.push_back(std::move(rule));
        }
        if (rules.empty()) throw std::invalid_argument("Empty coat matrix");
        CoatMatrix result;
        result.plan_ = ChannelPlan<CoatValues::key_compare>(rules);
        return result;
    }

public:
    CoatValues evaluate(const Colours& colours, std::uint64_t seed) const {
        const auto inputs = coatInputs(colours, seed);
        return plan_.evaluate([&](const std::string& name) { return inputs.at(name); },
                              NamedOutput<CoatValues>{});
    }

private:
    ChannelPlan<CoatValues::key_compare> plan_;
};
}
