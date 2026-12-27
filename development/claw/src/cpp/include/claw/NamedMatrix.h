#pragma once
#include "MatrixKernel.h"
#include <cmath>
#include <cstdint>
#include <map>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace claw {
enum class MorphFunction : std::uint32_t { linear, positive, negative, smoothstep, power, constant };
inline std::string_view morphFunctionName(MorphFunction value) {
    switch (value) {
    case MorphFunction::linear: return "linear";
    case MorphFunction::positive: return "positive";
    case MorphFunction::negative: return "negative";
    case MorphFunction::smoothstep: return "smoothstep";
    case MorphFunction::power: return "power";
    case MorphFunction::constant: return "constant";
    }
    return {};
}
inline MorphFunction parseMorphFunction(std::string_view value) {
    for (std::uint32_t index = 0; index <= 5; ++index) {
        const auto function = static_cast<MorphFunction>(index);
        if (morphFunctionName(function) == value) return function;
    }
    throw std::invalid_argument("Unknown morph function");
}
struct MorphLinkRule {
    std::string source, target;
    float gain{}, cap{};
    MorphFunction function{MorphFunction::linear};
    std::uint32_t exponent{2};
    float value{};
    [[nodiscard]] bool constant() const { return function == MorphFunction::constant; }
    [[nodiscard]] bool active() const { return claw_matrix_gain_active(gain) != 0; }
    [[nodiscard]] double transform(double input) const {
        return claw_matrix_transform(input, static_cast<std::uint32_t>(function), exponent, value);
    }
};
inline std::int32_t morphSourceKind(std::string_view name) {
    if (name.size() > 160) return -1;
    return claw_matrix_source_kind(name.data(), static_cast<std::uint32_t>(name.size()));
}
inline bool morphRuleWellFormed(const MorphLinkRule& rule) {
    return (rule.constant() ? rule.source.empty() : morphSourceKind(rule.source) >= 0) &&
        morphSourceKind(rule.target) == 0 && !morphFunctionName(rule.function).empty() &&
        std::isfinite(rule.gain) && std::isfinite(rule.cap) && std::isfinite(rule.value) &&
        rule.cap > 0 && rule.cap <= 1 && (rule.constant() || rule.value == 0) &&
        (rule.function == MorphFunction::power ? rule.exponent >= 1 && rule.exponent <= 8 : rule.exponent == 2);
}
template<class Values>
struct NamedOutput {
    Values operator()(const auto& slots, std::span<const float> values) const {
        Values result;
        for (const auto& [name, slot] : slots) result.emplace_hint(result.end(), name, values[slot]);
        return result;
    }
};

// Own all names: plans can outlive XML buffers and move with their profile.
// Read in first-use order. A constant has no source slot.
template<class Compare>
class ChannelPlan {
    static constexpr std::uint32_t constant = UINT32_MAX;
    std::vector<std::string> inputs_;
    std::map<std::string, std::uint32_t, Compare> outputs_;
    std::vector<std::uint32_t> slots_;
    std::vector<CLAWMatrixRule> edges_;
public:
    explicit ChannelPlan(std::span<const MorphLinkRule> rules = {}) {
        std::map<std::string_view, std::uint32_t, Compare> indices;
        edges_.reserve(rules.size());
        slots_.reserve(rules.size());
        for (const auto& rule : rules) {
            if (!rule.active()) continue;
            auto slot = constant;
            if (!rule.constant()) {
                const auto [it, added] = indices.try_emplace(rule.source, static_cast<std::uint32_t>(inputs_.size()));
                if (added) inputs_.push_back(rule.source);
                slot = it->second;
            }
            slots_.push_back(slot);
            const auto target = outputs_.try_emplace(rule.target, static_cast<std::uint32_t>(outputs_.size())).first;
            edges_.push_back({target->second, static_cast<std::uint32_t>(rule.function), rule.exponent,
                              0.F, rule.gain, rule.cap, rule.value});
        }
    }

    // Readers return a float. The output adapter receives a complete local
    // snapshot only on success. Neither adapter is called by the numeric kernel.
    template<class Read, class Decode>
    auto evaluate(Read read, Decode decode) const {
        std::vector<float> inputs;
        inputs.reserve(inputs_.size());
        for (const auto& name : inputs_) inputs.push_back(read(name));
        auto matrix = edges_;
        for (std::size_t i = 0; i < matrix.size(); ++i)
            if (slots_[i] != constant) matrix[i].input = inputs[slots_[i]];
        const auto count = static_cast<std::uint32_t>(outputs_.size());
        std::vector<float> values(count);
        std::vector<double> sums(count);
        if (claw_matrix_evaluate(matrix.data(), static_cast<std::uint32_t>(matrix.size()),
                                 values.data(), sums.data(), count))
            throw std::runtime_error("morph matrix kernel rejected profile/arithmetic");
        return decode(outputs_, std::span<const float>(values));
    }
};
}
