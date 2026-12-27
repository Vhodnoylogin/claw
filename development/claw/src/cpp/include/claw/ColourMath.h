#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <string>
#include <string_view>

namespace claw::appearance {
using RGB = std::array<float, 3>;
inline bool unitValue(float value) { return std::isfinite(value) && value >= 0 && value <= 1; }
inline bool valid(const RGB& rgb) {
    return std::all_of(rgb.begin(), rgb.end(), unitValue);
}
inline RGB unpack(std::uint32_t rgb) {
    return {float((rgb >> 16) & 255) / 255, float((rgb >> 8) & 255) / 255, float(rgb & 255) / 255};
}
inline std::uint32_t pack(const RGB& rgb) {
    std::uint32_t value{};
    for (float x : rgb) value = (value << 8) | static_cast<std::uint32_t>(std::lround(std::clamp(x, 0.0F, 1.0F) * 255));
    return value;
}
// CCLR v1 persists the source palette as RGB bytes. Use that same precision
// before the first application, so saving/loading cannot change a final tint.
inline std::optional<RGB> paletteColour(const RGB& rgb) {
    if (!valid(rgb)) return std::nullopt;
    return unpack(pack(rgb));
}
// SKEE's immediate key7 write unpacks an RGB integer to the material. Compare
// at that transport's precision, while rejecting non-finite shader values.
inline bool matchesPackedTint(const RGB& actual, std::uint32_t expected) {
    return expected <= 0xFFFFFF && valid(actual) && pack(actual) == expected;
}
// Multiplicative material tint, not replacement albedo. Keep enough light to
// read dark fur; it cannot turn a baked dark diffuse into a white texture.
inline RGB coatTint(const RGB& human, bool fur) {
    RGB result{};
    const float floor = fur ? 0.28F : 0.45F;
    for (unsigned i = 0; i != 3; ++i) result[i] = floor + (1 - floor) * human[i];
    return result;
}
struct Colours {
    RGB skin{}, hair{};
    bool hasSkin{}, hasHair{}, renderedHair{};
    bool operator==(const Colours&) const = default;
};
inline bool valid(const Colours& value) {
    return (!value.hasSkin || valid(value.skin)) && (!value.hasHair || valid(value.hair)) &&
        (!value.renderedHair || value.hasHair);
}

// Source and measured palette coordinates are normalized sRGB. Compare in
// linear RGB, never compare a linear DDS mean with an encoded source directly.
inline double coatLinear(double value) {
    return value <= .04045 ? value / 12.92 : std::pow((value + .055) / 1.055, 2.4);
}
inline double coatDistance(const RGB& left, const RGB& right) {
    double sum{};
    for (unsigned i = 0; i < 3; ++i) { const auto delta = coatLinear(left[i]) - coatLinear(right[i]); sum += delta * delta; }
    return sum;
}

// Standard Oklab conversion of normalized encoded sRGB. This material adapter,
// not the shared numerical matrix, owns colour-space interpretation.
inline std::array<double, 3> coatOklab(const RGB& rgb) {
    const auto r = coatLinear(rgb[0]), g = coatLinear(rgb[1]), b = coatLinear(rgb[2]);
    const auto l = std::cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * b);
    const auto m = std::cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * b);
    const auto s = std::cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * b);
    return {.2104542553 * l + .7936177850 * m - .0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + .4505937099 * s,
        .0259040371 * l + .7827717662 * m - .8086757660 * s};
}

// These are mathematical channels, not SKEE morph identifiers.
using CoatValues = std::map<std::string, float, std::less<>>;
inline std::optional<float> unitChannel(const CoatValues& values, std::string_view name) {
    const auto found = values.find(name);
    if (found == values.end() || !unitValue(found->second)) return {};
    return found->second;
}

struct CoatDye {
    std::optional<std::uint32_t> tint;
    float opacity{1};
};
struct CoatDyes {
    CoatDye body, hair;
    [[nodiscard]] bool active() const { return body.tint.has_value() || hair.tint.has_value(); }
};
inline const CoatDye& coatSurfaceDye(const CoatDyes& dyes, std::string_view surface) {
    return surface == "body" ? dyes.body : dyes.hair;
}

inline float coatLuma(const RGB& colour) {
    return .2126F * colour[0] + .7152F * colour[1] + .0722F * colour[2];
}

// FaceGen RGB overlay uses 0.5 as its neutral input. Adjust its lightness
// and chroma independently while leaving the original diffuse in the material.
inline std::uint32_t coatOverlay(const RGB& colour, float saturation) {
    const float luma = coatLuma(colour);
    const float lightness = .5F + .55F * (luma - .5F);
    RGB tint{};
    for (std::size_t i = 0; i < tint.size(); ++i)
        tint[i] = lightness + saturation * (colour[i] - luma);
    return pack(tint);
}

inline CoatDyes coatDyes(const CoatValues& outputs, const Colours& colours) {
    const auto tint = [&](std::string_view red, std::string_view green, std::string_view blue,
                          std::string_view saturation) -> std::optional<std::uint32_t> {
        const auto r = unitChannel(outputs, red), g = unitChannel(outputs, green);
        const auto b = unitChannel(outputs, blue), s = unitChannel(outputs, saturation);
        if (!r || !g || !b || !s) return {};
        return coatOverlay({*r, *g, *b}, *s);
    };
    CoatDyes result;
    if (colours.hasSkin)
        result.body.tint = tint("dye.body.red", "dye.body.green", "dye.body.blue", "dye.body.saturation");
    if (colours.hasHair) {
        result.hair.tint = tint("dye.hair.red", "dye.hair.green", "dye.hair.blue", "dye.hair.saturation");
        if (result.hair.tint)
            result.hair.opacity = std::max(.8F, unitChannel(outputs, "dye.hair.opacity").value_or(1.F));
    }
    return result;
}
}
