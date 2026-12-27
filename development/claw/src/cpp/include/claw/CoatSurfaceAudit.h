#pragma once
#include "claw/ColourMath.h"
#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace claw::appearance {
inline constexpr std::size_t coatAuditMaxObjects = 512, coatAuditMaxSurfaces = 64;
inline constexpr std::size_t coatAuditMaxName = 128, coatAuditMaxPath = 512;
inline constexpr std::uint64_t coatAuditMaxAgeMs = 2000;
inline constexpr std::size_t coatAuditMaxRowsBytes = 64000;
// The existing rows bound plus the fixed metadata envelope fit in 64 KiB.
// A String[] transport keeps each element below bounded native-call readers'
// per-string limits. Chunks are ordered fragments, not independent JSON values.
inline constexpr std::size_t coatAuditChunkBytes = 1024, coatAuditMaxChunks = 64;
inline constexpr std::size_t coatAuditMaxPayloadBytes = coatAuditChunkBytes * coatAuditMaxChunks;

// A loaded human can already have a queued audit before its first sampled root.
// Only a real coat attempt, binding, unload or observed root change needs unbind.
constexpr bool coatRestorationNeedsUnbind(const void* currentRoot, const void* attemptedRoot,
    const void* sampledRoot, bool boundSurfaces) {
    return !currentRoot || attemptedRoot || boundSurfaces || (sampledRoot && sampledRoot != currentRoot);
}

// Each completed sample pins its geometry until the next one is published.
// Addresses cannot recycle between adjacent observations. Only opaque IDs leave
// the process; an object absent from the previous sample receives a fresh ID.
template<class Handle>
class CoatAuditGeometry final {
public:
    std::uint64_t observe(Handle handle, const CoatAuditGeometry& previous, std::uint64_t& nextId) {
        if (!handle.get() || entries_.size() >= coatAuditMaxSurfaces) return 0;
        const auto same = [&](const Entry& entry) { return entry.handle.get() == handle.get(); };
        if (std::ranges::any_of(entries_, same)) return 0;
        const auto found = std::ranges::find_if(previous.entries_, same);
        if (found == previous.entries_.end() && (!nextId || nextId == std::numeric_limits<std::uint64_t>::max()))
            return 0;
        const auto id = found == previous.entries_.end() ? nextId++ : found->id;
        entries_.push_back({std::move(handle), id});
        return id;
    }
private:
    struct Entry {
        Handle handle;
        std::uint64_t id{};
    };
    std::vector<Entry> entries_;
};

inline std::vector<std::string> coatAuditChunks(std::string_view payload) {
    if (payload.empty() || payload.size() > coatAuditMaxPayloadBytes) return {};
    // coatAuditQuote byte-escapes non-ASCII observations. Refuse a malformed
    // transport rather than splitting UTF-8 or silently changing its bytes.
    for (unsigned char byte : payload) if (!byte || byte >= 128) return {};
    std::vector<std::string> result;
    result.reserve((payload.size() + coatAuditChunkBytes - 1) / coatAuditChunkBytes);
    for (std::size_t offset = 0; offset < payload.size(); offset += coatAuditChunkBytes)
        result.emplace_back(payload.substr(offset, coatAuditChunkBytes));
    return result;
}

// Plain observations only. No renderer/scene pointer or desired texture/tint
// enters this transport. Lease booleans are explicit comparisons with CLAW's
// retained witnesses, rather than an assertion about arbitrary external owners.
struct CoatSurfaceObservation {
    std::string name;
    bool managed{};
    std::uint64_t geometryId{};
    std::optional<std::int32_t> materialType, feature;
    std::optional<std::string> diffusePath, diffuseResource;
    std::optional<RGB> tint;
    std::optional<float> materialAlpha, propertyAlpha, originalPropertyAlpha;
    std::optional<std::uint64_t> shaderFlags, originalShaderFlags;
    std::optional<bool> hasFadeNode, originalHasFadeNode, sameFadeNode;
    // -1 unavailable, 0 absent, 1 false boolean, 2 true boolean, 3 other type.
    int noTint{-1};
    bool tracked{}, ownProperty{}, ownMaterial{}, ownGuard{}, ownTextureSet{}, ownDiffuse{}, healthyLease{};
};
inline bool completeCoatLease(const std::vector<CoatSurfaceObservation>& rows, std::size_t expected,
    std::size_t optionalEarMatches = 0, std::size_t optionalChestMatches = 0) {
    if (optionalEarMatches > 1 || optionalChestMatches > 1) return false;
    std::size_t count{};
    for (const auto& row : rows) {
        if (!row.managed) continue;
        if (!row.tracked || !row.healthyLease || !row.ownDiffuse) return false;
        ++count;
    }
    return count && count == expected + optionalEarMatches + optionalChestMatches;
}
inline void appendAuditQuote(std::string& result, std::string_view value) {
    constexpr char hex[] = "0123456789abcdef";
    result += '"';
    for (unsigned char byte : value) {
        if (byte == '"' || byte == '\\') { result += '\\'; result += static_cast<char>(byte); }
        else if (byte < 32 || byte >= 127) {
            result += "\\u00"; result += hex[byte >> 4]; result += hex[byte & 15];
        } else result += static_cast<char>(byte);
    }
    result += '"';
}
inline std::string coatAuditQuote(std::string_view value) {
    std::string result;
    appendAuditQuote(result, value);
    return result;
}
inline std::string coatAuditNumber(float value) {
    if (!std::isfinite(value)) return "null";
    char text[64]{};
    const auto [end, ec] = std::to_chars(text, text + sizeof(text), value);
    return ec == std::errc{} ? std::string(text, end) : "null";
}
// Only 64-bit identifiers and shader flags are decimal strings. Missing fields
// have an explicit null value, including an unobserved boolean distinct from false.
struct CoatAuditFields {
    std::string& out;

    void write(bool value) { out += value ? "true" : "false"; }
    void write(int value) { out += std::to_string(value); }
    void write(float value) { out += coatAuditNumber(value); }
    void write(std::string_view value) { appendAuditQuote(out, value); }
    void write(std::uint64_t value) {
        char digits[std::numeric_limits<std::uint64_t>::digits10 + 1];
        const auto end = std::to_chars(digits, digits + sizeof(digits), value).ptr;
        out += '"'; out.append(digits, end); out += '"';
    }
    void write(const RGB& rgb) {
        out += '['; write(rgb[0]); out += ','; write(rgb[1]); out += ','; write(rgb[2]); out += ']';
    }
    template<class T> void write(const std::optional<T>& value) {
        if (value) write(*value);
        else out += "null";
    }
    void operator()(std::string_view key, const auto& value) {
        if (!out.empty() && out.back() != '{') out += ',';
        out += '"'; out += key; out += "\":";
        write(value);
    }
};

inline std::string coatAuditRows(const std::vector<CoatSurfaceObservation>& rows) {
    if (rows.empty() || rows.size() > coatAuditMaxSurfaces) return {};
    std::string result{"["};
    result.reserve(rows.size() * coatAuditMaxRowsBytes / coatAuditMaxSurfaces);
    CoatAuditFields field{result};
    for (const auto& row : rows) {
        if (row.name.size() > coatAuditMaxName || (row.diffusePath && row.diffusePath->size() > coatAuditMaxPath) ||
            (row.diffuseResource && row.diffuseResource->size() > coatAuditMaxPath) || row.noTint < -1 || row.noTint > 3) return {};
        if (result.size() > 1) result += ',';
        result += '{';
        field("name", row.name);
        field("managed", row.managed);
        if (row.geometryId) field("geometryId", row.geometryId);
        field("materialType", row.materialType);
        field("feature", row.feature);
        field("diffusePath", row.diffusePath);
        field("diffuseResource", row.diffuseResource);
        field("tint", row.tint);
        field("materialAlpha", row.materialAlpha);
        field("propertyAlpha", row.propertyAlpha);
        field("originalPropertyAlpha", row.originalPropertyAlpha);
        field("hasFadeNode", row.hasFadeNode);
        field("originalHasFadeNode", row.originalHasFadeNode);
        field("sameFadeNode", row.sameFadeNode);
        field("shaderFlags", row.shaderFlags);
        field("originalShaderFlags", row.originalShaderFlags);
        field("noTint", row.noTint);
        field("tracked", row.tracked);
        field("ownProperty", row.ownProperty);
        field("ownMaterial", row.ownMaterial);
        field("ownGuard", row.ownGuard);
        field("ownTextureSet", row.ownTextureSet);
        field("ownDiffuse", row.ownDiffuse);
        field("healthyLease", row.healthyLease);
        result += '}';
        if (result.size() > coatAuditMaxRowsBytes) return {};
    }
    result += ']';
    return result;
}

// A request revokes the previous sample immediately. Callers supply a monotonic
// main-task clock; reads never resolve an actor or touch a material. Stale or
// missing data is empty, never a cached desired/application result.
class CoatSurfaceAuditCache final {
public:
    bool begin(std::uint64_t token) {
        if (!token || pending_) return false;
        invalidate(); pending_ = token; return true;
    }
    void invalidate() { pending_ = 0; sampledAt_ = 0; payload_.clear(); }
    bool pending(std::uint64_t token) const { return token && pending_ == token; }
    void cancel(std::uint64_t token) { if (pending(token)) invalidate(); }
    bool publish(std::uint64_t token, std::uint64_t generation, std::uint64_t now,
        bool leaseRootCurrent, const std::vector<CoatSurfaceObservation>& rows,
        std::string_view appliedPattern = {}, std::optional<float> appliedVariation = {}) {
        if (!pending(token)) return false;
        if (!generation) { cancel(token); return false; }
        auto body = coatAuditRows(rows);
        if (body.empty()) { cancel(token); return false; }
        payload_ = R"({"schema":1,"stringEncoding":"bytes-u00xx")";
        CoatAuditFields field{payload_};
        field("sample", token);
        field("modelGeneration", generation);
        field("leaseRootCurrent", leaseRootCurrent);
        if (leaseRootCurrent && appliedVariation && *appliedVariation >= 0 && *appliedVariation <= 1 &&
            !appliedPattern.empty() && appliedPattern.size() <= 129) {
            payload_ += ",\"coatDecision\":{";
            field("pattern", appliedPattern);
            field("variation", *appliedVariation);
            payload_ += '}';
        }
        payload_ += ",\"surfaces\":";
        payload_ += body;
        pending_ = 0; sampledAt_ = now; return true;
    }
    [[nodiscard]] std::string read(std::uint64_t now) const {
        if (pending_ || payload_.empty() || now < sampledAt_ || now - sampledAt_ > coatAuditMaxAgeMs) return {};
        return payload_ + ",\"ageMs\":" + std::to_string(now - sampledAt_) + '}';
    }
private:
    std::uint64_t pending_{}, sampledAt_{};
    std::string payload_;
};
}
