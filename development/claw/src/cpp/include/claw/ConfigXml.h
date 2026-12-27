#pragma once
#include <pugixml.hpp>
#include <algorithm>
#include <cstddef>
#include <filesystem>
#include <fstream>
#include <initializer_list>
#include <stdexcept>
#include <string>
#include <string_view>

namespace claw::config {
struct XmlReadErrors {
    const char* size{"Missing, empty or oversized XML file"};
    const char* open{"XML read/size mismatch"};
    const char* read{"XML read/size mismatch"};
    const char* empty{size};
};

inline std::string readXml(const std::filesystem::path& path, std::size_t limit, XmlReadErrors errors = {}) {
    std::error_code ec;
    const auto size = std::filesystem::file_size(path, ec);
    if (ec || size > limit) throw std::invalid_argument(errors.size);
    if (!size) throw std::invalid_argument(errors.empty);
    std::ifstream stream(path, std::ios::binary);
    if (!stream) throw std::invalid_argument(errors.open);
    std::string text(static_cast<std::size_t>(size), '\0');
    if (!stream.read(text.data(), static_cast<std::streamsize>(size)) ||
        stream.peek() != std::char_traits<char>::eof() || stream.bad())
        throw std::invalid_argument(errors.read);
    return text;
}

inline bool bounded(std::string_view xml, std::size_t limit) {
    return !xml.empty() && xml.size() <= limit && xml.find('&') == xml.npos &&
        xml.find("<!") == xml.npos && xml.find("<?") == xml.npos;
}

enum class Text { ascii, allowHighBytes };
inline bool printable(std::string_view xml, Text text) {
    for (const unsigned char c : xml)
        if ((c < 32 && c != '\t' && c != '\n' && c != '\r') || c == 127 ||
            (text == Text::ascii && c > 127)) return false;
    return true;
}

inline bool duplicate(pugi::xml_node node, pugi::xml_attribute attribute) {
    // Pugi returns the first attribute by name. Reject later occurrences by identity.
    return node.attribute(attribute.name()) != attribute;
}
inline bool attributes(pugi::xml_node node, std::initializer_list<std::string_view> required,
    std::initializer_list<std::string_view> optional = {}) {
    std::size_t present{};
    for (const auto attr : node.attributes()) {
        if (duplicate(node, attr)) return false;
        const std::string_view name = attr.name();
        if (std::ranges::find(required, name) != required.end()) ++present;
        else if (std::ranges::find(optional, name) == optional.end()) return false;
    }
    return present == required.size();
}
}
