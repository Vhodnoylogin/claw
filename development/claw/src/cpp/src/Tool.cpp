#include "claw/Preset.h"
#include "claw/MorphProfiles.h"
#include "claw/BodyFamilyBindings.h"
#include <charconv>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <vector>

namespace {
bool parseNumber(std::string_view text, float& value) {
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), value);
    return error == std::errc{} && end == text.data() + text.size();
}

void writeNames(const auto& names) {
    std::cout << '[';
    const char* comma = "";
    for (const auto& name : names) {
        std::cout << comma << claw::jsonString(name);
        comma = ",";
    }
    std::cout << ']';
}

void writeMorphs(const claw::Morphs& morphs) {
    std::cout << '{';
    const char* comma = "";
    for (const auto& [name, value] : morphs) {
        std::cout << comma << claw::jsonString(name) << ':' << value;
        comma = ",";
    }
    std::cout << "}\n";
}

int bodyFamily(const claw::MorphProfileCatalog& profiles, const char* path, claw::Sex sex, bool observed) {
    claw::BodyFamilyBindings bindings;
    if (!bindings.loadFile(path, profiles)) { std::cerr << bindings.error() << '\n'; return 2; }
    std::vector<std::string> models;
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        if (!observed || models.size() == 512 || !claw::bodyMeshIdentity(line)) {
            std::cerr << "Expected at most 512 relative naked-skin NIF paths, or no paths for an unobserved source\n";
            return 2;
        }
        models.push_back(std::move(line));
    }
    if (std::cin.bad()) { std::cerr << "Could not read naked-skin model paths\n"; return 2; }
    const auto selection = bindings.select(sex, models, profiles, observed);
    const auto reason = [&] {
        using Reason = claw::BodyFamilySelection::Reason;
        switch (selection.reason) {
        case Reason::defaultFamily: return "default";
        case Reason::skinBinding: return "skin-binding";
        case Reason::ambiguous: return "ambiguous";
        case Reason::invalidBindings: return "invalid-bindings";
        }
        return "unknown";
    }();
    std::cout << "{\"schema\":\"claw-body-family-selection/1\",\"sourceObserved\":" << (observed ? "true" : "false")
        << ",\"modelCount\":" << models.size() << ",\"reason\":" << claw::jsonString(reason)
        << ",\"blocked\":" << (selection.blocked() ? "true" : "false") << ",\"profile\":"
        << (selection.profile ? claw::jsonString(selection.profile->id) : "null") << "}\n";
    return selection.profile && !selection.blocked() ? 0 : 2;
}

int matrixInfo(const claw::MorphFamilyProfile& profile) {
    std::map<std::string_view, std::int32_t, claw::MorphNameLess> sources;
    std::set<std::string_view, claw::MorphNameLess> targets;
    for (const auto& rule : profile.link.rules) if (rule.active()) {
        targets.emplace(rule.target);
        if (!rule.constant()) sources.emplace(rule.source, claw::morphSourceKind(rule.source));
    }
    std::cout << "{\"schema\":\"claw-matrix-input-graph/1\",\"profile\":" << claw::jsonString(profile.id)
        << ",\"sex\":" << claw::jsonString(profile.sex == claw::Sex::male ? "male" : "female")
        << ",\"activeRules\":" << profile.link.rules.size() << ",\"sources\":[";
    const char* comma = "";
    for (const auto& [name, kind] : sources) {
        std::cout << comma << "{\"name\":" << claw::jsonString(name) << ",\"kind\":"
            << claw::jsonString(kind == 1 ? "actor-weight" : kind == 2 ? "human-face" : kind == 3 ? "human-height" : "skee-morph") << '}';
        comma = ",";
    }
    std::cout << "],\"targets\":";
    writeNames(targets);
    std::cout << "}\n";
    return 0;
}

int evaluateMatrix(const claw::MorphFamilyProfile& profile, std::optional<float> rawWeight) {
    claw::Morphs inputs;
    std::string line;
    // Tab-separated names preserve legitimate embedded spaces.
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        const auto tab = line.find('\t');
        if (tab == std::string::npos) return 2;
        const auto name = std::string_view(line).substr(0, tab);
        float value{};
        if (!parseNumber(std::string_view(line).substr(tab + 1), value) ||
            !claw::sourceValueWellFormed(name, value) || !inputs.emplace(name, value).second) return 2;
    }
    auto link = profile.link;
    std::set<std::string_view> unavailable;
    const auto read = [&](std::string_view source) {
        if (const auto found = inputs.find(source); found != inputs.end()) return found->second;
        if (claw::actorWeightSource(source)) throw std::runtime_error("explicit actor weight input is missing");
        if (!claw::humanTraitSource(source)) return 0.F;
        unavailable.emplace(source);
        return claw_matrix_source_neutral(claw::morphSourceKind(source));
    };
    if (rawWeight) {
        if (inputs.contains("$actor.weight")) throw std::runtime_error("raw actor weight and normalized scalar stdin cannot be combined");
        link.captureActor(read, *rawWeight, read);
    } else link.capture(read);
    for (const auto source : unavailable) std::cerr << "Unavailable human source uses neutral input: " << source << '\n';
    std::cout << std::setprecision(std::numeric_limits<float>::max_digits10);
    writeMorphs(link.compose(profile.sex));
    return 0;
}

int printFamilies(const claw::MorphProfileCatalog& profiles) {
    std::cout << "{\"profiles\":["; const char* comma = "";
    for (const auto sex : {claw::Sex::male, claw::Sex::female}) {
        for (const auto& id : profiles.names(sex)) {
            const auto* profile = profiles.find(id, sex);
            std::cout << comma << "{\"id\":" << claw::jsonString(id) << ",\"family\":" << claw::jsonString(profile->sourceFamily)
                << ",\"sex\":" << claw::jsonString(sex == claw::Sex::male ? "male" : "female")
                << ",\"rules\":" << profile->link.rules.size() << '}';
            comma = ",";
        }
    }
    std::cout << "],\"defaults\":{"; comma = "";
    for (const auto sex : {claw::Sex::male, claw::Sex::female}) if (const auto* profile = profiles.defaultFor(sex)) {
        std::cout << comma << claw::jsonString(sex == claw::Sex::male ? "male" : "female") << ':' << claw::jsonString(profile->id);
        comma = ",";
    }
    std::cout << "}}\n"; return 0;
}
}

int main(int argc, char** argv) {
    const auto command = argc > 1 ? std::string_view(argv[1]) : std::string_view{};
    const bool body = command == "body-family" && (argc == 5 || argc == 6);
    const bool matrix = (command == "matrix" || command == "matrix-info") && (argc == 4 || argc == 6);
    const bool families = command == "families" && argc == 3;
    if (body || matrix || families) {
        const auto sex = body ? std::string_view(argv[4]) : std::string_view{};
        if (body && ((sex != "male" && sex != "female") ||
            (argc == 6 && std::string_view(argv[5]) != "--source-unobserved"))) return 2;
        claw::MorphProfileCatalog profiles;
        if (!profiles.loadFile(argv[2])) { std::cerr << profiles.error() << '\n'; return 2; }
        if (body) return bodyFamily(profiles, argv[3], sex == "female" ? claw::Sex::female : claw::Sex::male, argc == 5);
        if (families) return printFamilies(profiles);
        const auto* profile = profiles.find(argv[3]);
        if (!profile) { std::cerr << "Unknown matrix profile\n"; return 2; }
        if (command == "matrix-info") return argc == 4 ? matrixInfo(*profile) : 2;
        try {
            std::optional<float> rawWeight;
            if (argc == 6) {
                if (std::string_view(argv[4]) != "--actor-weight-raw" || !parseNumber(argv[5], rawWeight.emplace())) return 2;
                (void)claw::normalizedActorWeight(*rawWeight);
            }
            return evaluateMatrix(*profile, rawWeight);
        } catch (const std::exception& error) { std::cerr << error.what() << '\n'; return 2; }
    }
    if (argc != 3 && argc != 6) {
        std::cerr << "claw-preset-tool validate <CLAW-preset-directory>\n"
                     "claw-preset-tool body-family <MorphLinks.xml> <BodyFamilyBindings.xml> <male|female> [--source-unobserved] (one naked-skin NIF path per stdin line)\n"
                     "claw-preset-tool families <MorphLinks.xml>\n"
                     "claw-preset-tool matrix-info <MorphLinks.xml> <profile>\n"
                     "claw-preset-tool matrix <MorphLinks.xml> <profile> [--actor-weight-raw NPC0..100] (NAME<TAB>VALUE lines on stdin)\n"
                     "claw-preset-tool interpolate <directory> <preset> <male|female> <weight>\n";
        return 2;
    }
    claw::Catalog catalog;
    if (!catalog.loadDirectory(argv[2])) {
        for (const auto& error : catalog.diagnostics()) std::cerr << error.source << ": " << error.reason << '\n';
        return 2;
    }
    if (command == "validate" && argc == 3) {
        std::cout << "{\"presets\":" << catalog.size() << ",\"male\":";
        writeNames(catalog.names(claw::Sex::male));
        std::cout << ",\"female\":";
        writeNames(catalog.names(claw::Sex::female));
        std::cout << "}\n";
        return 0;
    }
    if (command == "interpolate" && argc == 6) {
        const std::string_view sex = argv[4];
        if (sex != "male" && sex != "female") return 2;
        const auto* preset = catalog.find(argv[3], sex == "female" ? claw::Sex::female : claw::Sex::male);
        float weight{};
        if (!preset || !parseNumber(argv[5], weight)) return 2;
        try {
            writeMorphs(claw::interpolate(*preset, weight));
            return 0;
        } catch (const std::exception& error) { std::cerr << error.what() << '\n'; }
    }
    return 2;
}
