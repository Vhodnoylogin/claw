#pragma once

#include "claw/Morphs.h"
#include <cstdint>
#include <filesystem>
#include <functional>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace claw {
inline constexpr auto presetRelativePath = "CalienteTools/BodySlide/SliderPresets/CLAW";

struct Endpoints {
    float low{};
    float high{};
};

struct Preset {
    std::string name;
    Sex sex{};
    std::map<std::string, Endpoints, MorphNameLess> sliders;
    std::string source;
};

struct Diagnostic {
    std::string source;
    std::string reason;
};

struct PresetSelection {
    const Preset* preset;
    bool reassigned;
};

class Catalog {
public:
    // A catalog containing any invalid file/preset is unusable (fail closed).
    bool loadDirectory(const std::filesystem::path& directory, bool optional = false);
    bool loadXml(std::string_view xml, std::string source);
    void clear();
    [[nodiscard]] PresetSelection select(std::string_view saved, Sex previous, Sex desired,
                                         std::uint64_t save, std::uint64_t actor) const;
    [[nodiscard]] const Preset* find(std::string_view name, std::optional<Sex> sex = {}) const;
    [[nodiscard]] const Preset* choose(std::string_view identity, Sex sex) const;
    [[nodiscard]] std::vector<std::string> names(Sex sex) const;
    [[nodiscard]] const std::vector<Diagnostic>& diagnostics() const { return errors_; }
    [[nodiscard]] bool valid() const { return errors_.empty() && !presets_.empty(); }
    [[nodiscard]] std::size_t size() const { return valid() ? presets_.size() : 0; }
private:
    bool fail(std::string source, std::string reason);
    std::map<std::string, Preset, std::less<>> presets_;
    std::vector<Diagnostic> errors_;
};

[[nodiscard]] Morphs interpolate(const Preset& preset, float actorWeight);
// Verify the entire owned public allowlist; omitted/sparse values must read zero.
[[nodiscard]] bool verifyOwnMorphs(const Morphs& expected,
    const std::function<float(std::string_view)>& read, float tolerance = 0.0001F);
[[nodiscard]] std::uint64_t stableHash(std::string_view identity);
[[nodiscard]] std::string jsonString(std::string_view value);
}
