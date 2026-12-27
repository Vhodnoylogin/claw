#pragma once
#include "claw/NamedMatrix.h"
#include "claw/Morphs.h"
#include <algorithm>
#include <cmath>
#include <functional>
#include <map>
#include <optional>
#include <set>
#include <stdexcept>
#include <utility>

namespace claw {
inline bool actorWeightSource(std::string_view name) { return morphSourceKind(name) == 1; }
inline bool humanTraitSource(std::string_view name) { return morphSourceKind(name) >= 2; }
inline float normalizedActorWeight(float rawNPCWeight) {
    if (!std::isfinite(rawNPCWeight) || rawNPCWeight < 0.F || rawNPCWeight > 100.F)
        throw std::runtime_error("actor weight is unavailable or outside0..100");
    return rawNPCWeight / 100.F;
}
inline bool sourceValueWellFormed(std::string_view name, float value) {
    return claw_matrix_source_value_valid(morphSourceKind(name), value) != 0;
}
struct ActorChannelInput {
    const std::function<float(std::string_view)>& morph;
    float weight;
    const std::function<float(std::string_view)>& human;

    float operator()(std::string_view name) const {
        const auto kind = morphSourceKind(name);
        if (kind >= 2) return human(name);
        return kind == 1 ? normalizedActorWeight(weight) : morph(name);
    }
};

struct LinkedMorphOutput {
    Sex sex;
    Morphs operator()(const auto& slots, std::span<const float> values) const {
        auto result = NamedOutput<Morphs>{}(slots, values);
        for (const auto name : recognizedMorphs(sex)) result.try_emplace(std::string(name), 0.F);
        return result;
    }
};

struct MorphLink {
    std::string profile;
    std::vector<MorphLinkRule> rules;
    Morphs sourceValues;
    bool captured{};
    [[nodiscard]] bool enabled() const { return !profile.empty(); }
    [[nodiscard]] std::string_view bindingError(Sex boundSex, Sex currentSex) const {
        return enabled() && boundSex != currentSex ?
            "linked profile sex differs from the actor; restore the bound sex or explicitly rebind the morph policy" : "";
    }
    [[nodiscard]] bool hasProviderSources() const {
        return std::any_of(rules.begin(), rules.end(), [](const auto& rule) {
            return rule.active() && !rule.constant() && morphSourceKind(rule.source) == 0;
        });
    }
    [[nodiscard]] std::string validationError(Sex sex) const {
        if (!enabled()) return rules.empty() && sourceValues.empty() && !captured ? "" : "disabled morph link contains state";
        if (!profileIdentifier(profile) || rules.size() > CLAW_MATRIX_MAX_RULES) return "invalid profile identifier or excessive rules";
        (void)sex; // The model's available names, not a compiled sex whitelist, determine geometry support.
        // Borrow names only while the rule list is immutable. Both ends use SKEE identity.
        using Targets = std::set<std::string_view, MorphNameLess>;
        std::map<std::string_view, Targets, MorphNameLess> sources;
        std::map<std::string_view, float, MorphNameLess> caps;
        for (const auto& rule : rules) {
            if (!morphRuleWellFormed(rule)) return "invalid morph rule identifier, finite parameter or function";
            if (!rule.active()) continue;
            if (!sources[rule.source].insert(rule.target).second) return "duplicate active source/target edge";
            const auto [it, inserted] = caps.try_emplace(rule.target, rule.cap);
            if (!inserted && it->second != rule.cap) return "inconsistent active target caps";
        }
        sources.erase(std::string_view{}); // Constants share the empty key, never a captured input.
        if (caps.size() > CLAW_MATRIX_MAX_TARGETS) return "excessive linked output targets";
        for (const auto& rule : rules)
            if (rule.active() && sources.contains(rule.target)) return "active human source overlaps a wolf output: " + rule.target;
        if (!captured) return sourceValues.empty() ? "" : "uncaptured morph link contains source values";
        if (sourceValues.size() != sources.size()) return "source snapshot does not match active rules";
        for (const auto& [name, value] : sourceValues)
            if (!sources.contains(name) || !sourceValueWellFormed(name, value)) return "invalid active source snapshot";
        return "";
    }
    [[nodiscard]] bool valid(Sex sex) const { return validationError(sex).empty(); }
    // Atomic configuration/load normalization. Old co-saves can retain values
    // for now-inactive sources; only those declared by the old rules may be
    // removed. Unrelated/missing active/nonfinite entries remain errors.
    [[nodiscard]] std::optional<MorphLink> normalized(Sex sex, std::string* error = nullptr) const {
        auto fail = [&](std::string reason) { if (error) *error = std::move(reason); return std::nullopt; };
        if (!enabled() && (!rules.empty() || !sourceValues.empty() || captured)) return fail("disabled morph link contains state");
        if (rules.size() > CLAW_MATRIX_MAX_RULES) return fail("excessive morph link rules");
        if (!captured && !sourceValues.empty()) return fail("uncaptured morph link contains source values");
        std::map<std::string_view, bool, MorphNameLess> activeSources;
        for (const auto& rule : rules) {
            if (!morphRuleWellFormed(rule)) return fail("invalid morph rule identifier, finite parameter or function");
            if (!rule.constant() && !sourceValues.empty()) activeSources[rule.source] |= rule.active();
        }
        for (const auto& [name, value] : sourceValues)
            if (!activeSources.contains(name) || !sourceValueWellFormed(name, value)) return fail("invalid declared source snapshot");
        MorphLink staged = *this;
        std::erase_if(staged.rules, [](const auto& rule) { return !rule.active(); });
        std::erase_if(staged.sourceValues, [&](const auto& row) { return !activeSources.at(row.first); });
        if (auto reason = staged.validationError(sex); !reason.empty()) return fail(std::move(reason));
        if (error) error->clear();
        return staged;
    }
    bool canonicalize(Sex sex, std::string* error = nullptr) {
        auto staged = normalized(sex, error);
        if (!staged) return false;
        *this = std::move(*staged);
        return true;
    }
    [[nodiscard]] std::string sourceConflict(const Morphs& previousOutputs) const {
        for (const auto& rule : rules)
            if (rule.active() && !rule.constant() && morphSourceKind(rule.source) == 0 && previousOutputs.contains(rule.source))
                return rule.source;
        return {};
    }
    void capture(const std::function<float(std::string_view)>& read) {
        Morphs observed;
        for (const auto& rule : rules) if (rule.active() && !rule.constant() && !observed.contains(rule.source)) {
            const auto value = read(rule.source);
            if (!sourceValueWellFormed(rule.source, value)) throw std::runtime_error("invalid applied morph or explicit actor scalar");
            observed.emplace(rule.source, value);
        }
        sourceValues = std::move(observed); captured = true;
    }
    // Game adapter only: provider values are already effective. Raw NPC weight
    // is read only for an explicitly declared scalar and normalized once.
    void captureActor(const std::function<float(std::string_view)>& readMorph, float rawNPCWeight) {
        captureActor(readMorph, rawNPCWeight, [](std::string_view) -> float {
            throw std::runtime_error("human trait requires the explicit human snapshot adapter");
        });
    }
    void captureActor(const std::function<float(std::string_view)>& readMorph, float rawNPCWeight,
        const std::function<float(std::string_view)>& readHuman) {
        capture(ActorChannelInput{readMorph, rawNPCWeight, readHuman});
    }
    void captureActor(const std::function<float(std::string_view)>& readMorph, float rawNPCWeight,
        Sex boundSex, Sex currentSex) {
        if (const auto error = bindingError(boundSex, currentSex); !error.empty()) throw std::runtime_error(std::string(error));
        captureActor(readMorph, rawNPCWeight);
    }
    [[nodiscard]] Morphs compose(Sex sex) const {
        if (!valid(sex) || !captured) throw std::runtime_error("morph link profile/source is unavailable or invalid");
        // Linked output starts neutral. Independent presets and unmapped traits
        // cannot contribute; actor weight contributes only as a declared input.
        return ChannelPlan<MorphNameLess>(rules).evaluate(
            [&](const std::string& name) { return sourceValues.at(name); }, LinkedMorphOutput{sex});
    }
};

// Keep catalog lookup, selection and weight interpolation lazy: linked actors
// need none of them, including when the independent catalog is absent/invalid.
template <class Independent>
[[nodiscard]] Morphs resolveMorphs(const MorphLink& link, Sex sex, Independent&& independent) {
    if (link.enabled()) return link.compose(sex);
    return std::forward<Independent>(independent)();
}
}
