#include "ActorRuntime.h"
#include "Runtime.h"
#include "claw/Appearance.h"
#include "claw/MorphRuleSerialization.h"
#include "claw/MorphOwnership.h"
#include <algorithm>
#include <bit>
#include <limits>
#include <set>
#include <stdexcept>
#include <vector>

#ifdef interface
#undef interface
#endif

namespace claw::runtime {

namespace {
constexpr std::uint32_t serializationID = 0x444C5743; // CWLD, exclusive to this companion
constexpr std::uint32_t sessionRecord = 0x534C5743;
constexpr std::uint32_t actorRecord = 0x414C5743;

// Versioned little-endian records, no serialized compiler padding or pointers.
using Bytes = std::vector<std::uint8_t>;
void u32(Bytes& out, std::uint32_t value) { for (int shift = 0; shift < 32; shift += 8) out.push_back(static_cast<std::uint8_t>(value >> shift)); }
void u64(Bytes& out, std::uint64_t value) { u32(out, static_cast<std::uint32_t>(value)); u32(out, static_cast<std::uint32_t>(value >> 32)); }
void string(Bytes& out, const std::string& value) { u32(out, static_cast<std::uint32_t>(value.size())); out.insert(out.end(), value.begin(), value.end()); }
void writeMorphs(Bytes& out, const claw::Morphs& values) {
    u32(out, static_cast<std::uint32_t>(values.size()));
    for (const auto& [name, value] : values) {
        string(out, name);
        u32(out, std::bit_cast<std::uint32_t>(value));
    }
}
struct Reader {
    const Bytes& data; std::size_t offset{};
    std::uint32_t u32() {
        if (data.size() - offset < 4) throw std::runtime_error("truncated serialized integer");
        std::uint32_t value{};
        for (int shift = 0; shift < 32; shift += 8) value |= static_cast<std::uint32_t>(data[offset++]) << shift;
        return value;
    }
    std::uint64_t u64() { const auto low = u32(); return low | (static_cast<std::uint64_t>(u32()) << 32); }
    float f32() { return std::bit_cast<float>(u32()); }
    std::string string() {
        const auto length = u32();
        if (length > 160 || length > data.size() - offset) throw std::runtime_error("invalid serialized string length");
        std::string result(data.begin() + offset, data.begin() + offset + length); offset += length; return result;
    }
};

void revert(SKSE::SerializationInterface*) {
    disarmInitialWorld(claw::InitialWorldDisarm::revert, true);
    SKSE::log::info("CLAW lifecycle serialization-revert epoch={}", currentWorld().epoch.load());
    {
        std::lock_guard lock(actors().mutex);
        resetSession(SessionReset::serialization);
    }
    queuePinCollection(); // Never release the last intrusive pin on a VM callback.
}
} // namespace

void ActorRuntime::save(SKSE::SerializationInterface* interface) {
    std::lock_guard lock(mutex);
    Bytes session; u64(session, namespaceID); u64(session, nextIdentity);
    if (!interface->WriteRecord(sessionRecord, 1, session.data(), static_cast<std::uint32_t>(session.size()))) SKSE::log::error("Session serialization failed");
    for (const auto& [id, state] : states) {
        std::string normalizationError;
        const auto savedLink = state.link.normalized(state.sex, &normalizationError);
        if (!savedLink) {
            SKSE::log::error("CLAW actor {:08X} cannot save invalid morph link: {}", id, normalizationError);
            continue;
        }
        // Zero is already an unavailable VM identity in record v1. Preserve hard
        // quarantine across saves without inventing a new persistence format.
        Bytes row; u32(row, id); u64(row, state.identity); u64(row, state.quarantined ? 0 : state.vmHandle); string(row, state.preset);
        u32(row, static_cast<std::uint32_t>(state.sex)); u32(row, state.suppressed ? 1 : 0);
        writeMorphs(row, state.cache);
        string(row, savedLink->profile); u32(row, static_cast<std::uint32_t>(savedLink->rules.size()));
        const auto writeString = [&](const auto& value) { string(row, value); };
        const auto writeInt = [&](auto value) { u32(row, value); };
        for (const auto& rule : savedLink->rules) claw::writeMorphRule(rule, writeString, writeInt);
        u32(row, savedLink->captured ? 1 : 0);
        writeMorphs(row, savedLink->sourceValues);
        for (const float weight : {state.humanWeight, state.beastWeight}) u32(row, std::bit_cast<std::uint32_t>(weight));
        claw::writeHumanTraits(state.humanTraits, writeInt, writeString);
        if (!interface->WriteRecord(actorRecord, claw::actorMatrixRecordVersion, row.data(), static_cast<std::uint32_t>(row.size()))) SKSE::log::error("Actor {:08X} serialization failed", id);
    }
    coats.save(interface);
}

void ActorRuntime::load(SKSE::SerializationInterface* interface) {
    disarmInitialWorld(claw::InitialWorldDisarm::serializationLoad, true);
    SKSE::log::info("CLAW lifecycle serialization-load epoch={}", currentWorld().epoch.load());
    std::unique_lock lock(mutex);
    resetSession(SessionReset::serialization);
    std::uint32_t type{}, version{}, length{};
    bool sessionFound = false;
    std::set<std::uint64_t> identities;
    while (interface->GetNextRecordInfo(type, version, length)) {
        if (coats.loadRecord(interface, type, version, length)) continue;
        if (type != sessionRecord && type != actorRecord) continue;
        if ((version != 1 && !(type == actorRecord && (version >= 2 && version <= claw::actorMatrixRecordVersion))) ||
            length > (type == actorRecord ? claw::actorRecordByteLimit(version) : 16384U)) { SKSE::log::error("Unsupported/corrupt CLAW record"); continue; }
        Bytes bytes(length);
        if (interface->ReadRecordData(bytes.data(), length) != length) { SKSE::log::error("Truncated CLAW record"); continue; }
        try {
            Reader reader{bytes};
            if (type == sessionRecord) {
                if (sessionFound) throw std::runtime_error("duplicate session record");
                const auto loadedNamespace = reader.u64(), loadedNext = reader.u64();
                if (!loadedNamespace || !loadedNext || loadedNext == std::numeric_limits<std::uint64_t>::max() || reader.offset != bytes.size())
                    throw std::runtime_error("invalid session record");
                namespaceID = loadedNamespace; nextIdentity = loadedNext; sessionFound = true;
                continue;
            }
            const auto oldID = reader.u32(); State state; state.identity = reader.u64();
            const auto oldHandle = reader.u64(); state.preset = reader.string();
            const auto sex = reader.u32(), suppressed = reader.u32(), count = reader.u32();
            if (sex > 1 || suppressed > 1 || count > claw::maxLinkedCacheMorphs || !state.identity || state.identity == std::numeric_limits<std::uint64_t>::max() || !identities.insert(state.identity).second)
                throw std::runtime_error("invalid actor identity/family/cache");
            state.sex = static_cast<claw::Sex>(sex); state.suppressed = suppressed != 0;
            for (std::uint32_t index = 0; index < count; ++index) {
                const auto name = reader.string(); const auto value = reader.f32();
                if (!claw::morphNameIdentifier(name) || !std::isfinite(value) || value < 0 || value > 1 || !state.cache.emplace(name, value).second)
                    throw std::runtime_error("invalid serialized morph");
            }
            bool scalarRebindRequired = false;
            if (version >= 2) {
                state.link.profile = reader.string(); const auto ruleCount = reader.u32();
                const std::uint32_t maxLinkEntries = claw::actorRuleLimit(version);
                if (ruleCount > maxLinkEntries) throw std::runtime_error("excessive morph link rules");
                for (std::uint32_t index = 0; index < ruleCount; ++index) {
                    state.link.rules.push_back(claw::readMorphRule(reader, version));
                }
                const auto captured = reader.u32(), sourceCount = reader.u32();
                if (captured > 1 || sourceCount > maxLinkEntries) throw std::runtime_error("invalid morph source snapshot");
                state.link.captured = captured != 0;
                for (std::uint32_t index = 0; index < sourceCount; ++index) {
                    const auto name = reader.string();
                    if (!state.link.sourceValues.emplace(name, reader.f32()).second) throw std::runtime_error("duplicate linked source");
                }
                scalarRebindRequired = claw::legacyActorInputNeedsRebind(state.link, version);
                std::string reason;
                if (!scalarRebindRequired && !state.link.canonicalize(state.sex, &reason)) throw std::runtime_error("invalid saved morph link profile: " + reason);
            } // Old v1 state remains independent; a preset name never opts into linkage.
            if (!claw::validMorphCache(state.cache, state.sex, state.link.enabled()))
                throw std::runtime_error("invalid saved linked/independent morph cache");
            if (version >= 4) {
                for (float* weight : {&state.humanWeight, &state.beastWeight}) {
                    *weight = reader.f32();
                    if (!std::isfinite(*weight) || (*weight != -1 && (*weight < 0 || *weight > 1)))
                        throw std::runtime_error("invalid saved NPC weight observation");
                }
            }
            if (version >= 7) {
                state.humanTraits = claw::readHumanTraits(reader);
                auto remap = [&](std::uint32_t& form) {
                    if (!form) return true;
                    RE::FormID resolved{};
                    if (!interface->ResolveFormID(form, resolved) || !resolved) return false;
                    form = resolved; return true;
                };
                if (!remap(state.humanTraits.race) || !remap(state.humanTraits.npc) || !remap(state.humanTraits.faceNPC)) {
                    state.humanTraits = {};
                    SKSE::log::warn("CLAW actor {:08X}: human trait provenance no longer resolves; snapshot invalidated", oldID);
                }
            }
            if (reader.offset != bytes.size()) throw std::runtime_error("trailing serialized actor bytes");
            if (scalarRebindRequired) {
                // Retain this actor record so a scan cannot silently adopt a
                // new default. Existing suppression survives future saves and
                // only an explicit manual policy rebind may resume linkage.
                state.link = {}; state.cache.clear(); state.suppressed = true;
                logError(state, "legacy reserved actor/human source or target rejected; linkage suppressed until explicit rebind");
            }
            RE::FormID id{};
            if (interface->ResolveFormID(oldID, id)) {
                if (!id || states.contains(id) || states.size() >= maxActors) throw std::runtime_error("duplicate/excessive actor record");
                if (!oldHandle || !interface->ResolveHandle(oldHandle, state.vmHandle) || !state.vmHandle) {
                    state.quarantined = true;
                    logError(state, "saved VM deletion identity cannot be resolved; assignment quarantined");
                }
                states.emplace(id, std::move(state));
            }
        } catch (const std::exception& error) { SKSE::log::error("CLAW co-save: {}", error.what()); }
    }
    if (!sessionFound) { states.clear(); coats.reset(); namespaceID = newNamespace(); nextIdentity = 1; }
    // Colour records cannot outlive the Distribution identity that owns them.
    // A rejected/quarantined actor record must not become a fresh colour lease.
    coats.retainIf([this](RE::FormID id, std::uint64_t identity, std::uint64_t seed) {
        const auto state = states.find(id);
        return state != states.end() && !state->second.quarantined &&
            (!identity || (identity == state->second.identity && seed == claw::appearance::coatSeed(namespaceID, identity)));
    });
    for (const auto& [id, state] : states) { (void)id; nextIdentity = std::max(nextIdentity, state.identity + 1); }
    lock.unlock();
    queuePinCollection();
}

void registerSerialization(const SKSE::SerializationInterface& serial) {
    serial.SetUniqueID(serializationID);
    serial.SetSaveCallback([](SKSE::SerializationInterface* api) { actors().save(api); });
    serial.SetLoadCallback([](SKSE::SerializationInterface* api) { actors().load(api); });
    serial.SetRevertCallback(revert);
    serial.SetFormDeleteCallback([](RE::VMHandle handle) { actors().deleted(handle); });
}

} // namespace claw::runtime
