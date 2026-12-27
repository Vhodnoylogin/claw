#pragma once
#include "claw/ConfigXml.h"
#include "claw/NamedMatrix.h"
#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <map>
#include <set>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace claw::config {
// Called only after from_chars consumed a syntactically complete decimal.
// A range error with decimal magnitude below zero is underflow, never overflow.
// Saturating the textual exponent avoids integer overflow on hostile input;
// its bound dominates every possible significand offset within this file.
inline bool negativeDecimalMagnitude(std::string_view text) {
    if (text.front() == '-') text.remove_prefix(1);
    const auto e = text.find_first_of("eE");
    const auto mantissa = text.substr(0, e);
    const auto point = mantissa.find('.');
    const auto beforePoint = point == mantissa.npos ? mantissa.size() : point;
    std::int64_t digit{}, first = -1;
    for (const char ch : mantissa) if (ch != '.') {
        if (ch != '0' && first < 0) first = digit;
        ++digit;
    }
    if (first < 0) return true;
    std::int64_t exponent{};
    if (e != text.npos) {
        auto value = text.substr(e + 1);
        const bool negative = value.front() == '-';
        if (value.front() == '-' || value.front() == '+') value.remove_prefix(1);
        const auto bound = static_cast<std::int64_t>(text.size()) * 2 + 1024;
        for (const char ch : value) exponent = std::min(bound, exponent * 10 + ch - '0');
        if (negative) exponent = -exponent;
    }
    return exponent + static_cast<std::int64_t>(beforePoint) - first - 1 < 0;
}

inline float coefficient(std::string_view text) {
    float result{};
    const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), result);
    if (!text.empty() && end == text.data() + text.size() && error == std::errc::result_out_of_range) {
        // from_chars reports both overflow and underflow as out_of_range.
        // Keep its original float32 rounding/syntax for ordinary inputs,
        // but normalize a finite decimal too small for float32 to signed zero.
        double wide{};
        const auto [wideEnd, wideError] = std::from_chars(text.data(), text.data() + text.size(), wide);
        if (wideEnd == text.data() + text.size() &&
            ((wideError == std::errc{} && std::isfinite(wide) && wide > -1 && wide < 1) ||
             (wideError == std::errc::result_out_of_range && negativeDecimalMagnitude(text))))
            return text.front() == '-' ? -0.F : 0.F;
    }
    if (text.empty() || end != text.data() + text.size() || error != std::errc{} || !std::isfinite(result))
        throw std::invalid_argument("Invalid finite family coefficient");
    return result;
}

inline bool ruleAttributes(pugi::xml_node node) {
    const std::string_view function = node.attribute("function").value();
    if (function == "power") return attributes(node, {"source", "target", "gain", "cap", "function", "exponent"});
    if (function == "constant") return attributes(node, {"source", "target", "gain", "cap", "function", "value"});
    return attributes(node, {"source", "target", "gain", "cap"}, {"function"});
}

inline MorphLinkRule parseRule(pugi::xml_node rule) {
    if (rule.type() != pugi::node_element || std::string_view(rule.name()) != "Rule" ||
        !ruleAttributes(rule) || rule.first_child())
        throw std::invalid_argument("Unexpected rule/attribute/content");
    MorphLinkRule edge{rule.attribute("source").value(), rule.attribute("target").value(),
        coefficient(rule.attribute("gain").value()), coefficient(rule.attribute("cap").value())};
    if (rule.attribute("function")) edge.function = parseMorphFunction(rule.attribute("function").value());
    if (edge.function == MorphFunction::power) {
        const std::string_view text = rule.attribute("exponent").value();
        const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), edge.exponent);
        if (text.empty() || end != text.data() + text.size() || error != std::errc{})
            throw std::invalid_argument("Invalid exponent");
    }
    if (edge.constant()) edge.value = coefficient(rule.attribute("value").value());
    return edge;
}

// One cache per catalog load. Names are local identifiers, never caller-supplied
// paths. Only references in the index participate, in their declared order.
class MatrixParts {
public:
    MatrixParts(const std::filesystem::path& index, std::string_view prefix, std::size_t remaining)
        : directory_(index.parent_path() / "matrices"), prefix_(prefix), remaining_(remaining) {}

    std::vector<MorphLinkRule> rules(pugi::xml_node owner, bool indexed) {
        std::vector<MorphLinkRule> result;
        std::set<std::string> used;
        for (auto node : owner.children()) {
            if (!indexed) {
                result.push_back(parseRule(node));
                continue;
            }
            const std::string name = node.attribute("name").value();
            if (std::string_view(node.name()) != "Part" || !attributes(node, {"name"}) || node.first_child() ||
                !name.starts_with(prefix_) || name.size() <= prefix_.size() || name.size() > 64 ||
                name.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-") != name.npos ||
                !used.insert(name).second)
                throw std::invalid_argument("Invalid or repeated matrix part reference");
            auto [it, added] = cache_.try_emplace(name);
            if (added) load(name, it->second);
            const auto& part = it->second;
            if (result.size() + part.size() > CLAW_MATRIX_MAX_RULES)
                throw std::invalid_argument("Excessive combined matrix rules");
            result.insert(result.end(), part.begin(), part.end());
        }
        if (indexed && used.empty()) throw std::invalid_argument("Empty matrix index");
        return result;
    }

private:
    void load(const std::string& name, std::vector<MorphLinkRule>& part) {
        try {
            const auto xml = readXml(directory_ / (name + ".xml"), remaining_);
            pugi::xml_document doc;
            if (!bounded(xml, remaining_) || !printable(xml, Text::ascii) ||
                !doc.load_buffer(xml.data(), xml.size(), pugi::parse_default, pugi::encoding_utf8))
                throw std::invalid_argument("Malformed matrix part");
            remaining_ -= xml.size();
            const auto root = doc.document_element();
            if (std::string_view(root.name()) != "MatrixPart" || root.next_sibling() ||
                !attributes(root, {"schemaVersion", "name"}) || name != root.attribute("name").value() ||
                std::string_view(root.attribute("schemaVersion").value()) != "1" || !root.first_child())
                throw std::invalid_argument("Wrong or empty matrix part");
            for (auto rule : root.children()) {
                if (part.size() == CLAW_MATRIX_MAX_RULES) throw std::invalid_argument("Excessive part rules");
                part.push_back(parseRule(rule));
            }
        } catch (const std::invalid_argument& e) {
            throw std::invalid_argument(name + ": " + e.what());
        }
    }

    std::filesystem::path directory_;
    std::string_view prefix_;
    std::size_t remaining_;
    std::map<std::string, std::vector<MorphLinkRule>> cache_;
};
}
