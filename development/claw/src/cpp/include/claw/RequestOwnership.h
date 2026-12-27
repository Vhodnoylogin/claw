#pragma once

#include <cstddef>
#include <cstdint>
#include <limits>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <utility>

namespace claw {
// Process-local ownership only. Neither pointers nor these serials are save IDs.
struct RequestToken {
    std::uint64_t epoch{}, serial{}, owner{};
    bool operator==(const RequestToken&) const = default;
};
struct RequestBinding {
    RequestToken token{};
    std::uint64_t runtime{};
};

inline bool mayBindRestoredIdentity(std::uint64_t saved, std::uint64_t current, bool quarantined) {
    return !quarantined && saved && current && saved == current;
}

inline bool sameRuntimeActor(const void* bound, const void* resolved, const void* current) {
    return bound && bound == resolved && bound == current;
}
inline bool mayRunActorRequest(const void* pinned, const void* registered, bool sameID, bool deleted) {
    return pinned && pinned == registered && sameID && !deleted;
}

// Shared ownership policy only; caller owns the required release-thread contract.
template<class Key, class Value>
std::size_t collectUnshared(std::map<Key, std::shared_ptr<Value>>& owners) {
    std::size_t collected{};
    for (auto it = owners.begin(); it != owners.end();) {
        if (it->second.use_count() == 1) { it = owners.erase(it); ++collected; }
        else ++it;
    }
    return collected;
}

template<class Owner>
class RequestLedger {
public:
    struct Request { RequestToken token; Owner owner; std::string error; };
    explicit RequestLedger(std::size_t limit) : limit_(limit) {}

    std::optional<RequestToken> begin(std::uint32_t id, std::uint64_t epoch, std::uint64_t owner, Owner pin) {
        if (!id || !epoch || !owner || next_ == std::numeric_limits<std::uint64_t>::max() ||
            (rows_.size() >= limit_ && !rows_.contains(id))) return std::nullopt;
        const RequestToken token{epoch, next_++, owner};
        rows_.insert_or_assign(id, Request{token, std::move(pin), {}});
        return token;
    }
    // A live pool owner identifies pending work. After the pin is released,
    // a terminal error is visible only through the exact bound token and runtime.
    const Request* resolve(std::uint32_t id, std::uint64_t epoch, std::uint64_t poolOwner,
                           const RequestBinding* bound, std::uint64_t runtime) const {
        const auto row = rows_.find(id);
        if (row == rows_.end() || row->second.token.epoch != epoch) return nullptr;
        const auto& request = row->second;
        if (poolOwner && request.token.owner == poolOwner) return &request;
        return bound && runtime && bound->runtime == runtime && bound->token == request.token ? &request : nullptr;
    }
    const Request* find(std::uint32_t id, std::uint64_t owner, std::uint64_t epoch) const {
        return resolve(id, epoch, owner, nullptr, 0);
    }
    bool owns(std::uint32_t id, RequestToken token, std::uint64_t epoch) const {
        const auto* row = find(id, token.owner, epoch);
        return row && row->token == token;
    }
    // Compare-and-finish: stale work cannot erase or set an error on newer work.
    bool finish(std::uint32_t id, RequestToken token, std::uint64_t epoch, std::string error = {}) {
        const auto row = rows_.find(id);
        if (row == rows_.end() || token.epoch != epoch || row->second.token != token) return false;
        if (error.empty()) rows_.erase(row);
        else {
            row->second.error = std::move(error);
            row->second.owner = Owner{}; // Completed errors must not retain engine pins.
        }
        return true;
    }
    bool eraseOwner(std::uint32_t id, std::uint64_t owner) {
        const auto row = rows_.find(id);
        if (row == rows_.end() || row->second.token.owner != owner) return false;
        rows_.erase(row);
        return true;
    }
    void clear() { rows_.clear(); } // Never reuse a process-local request serial.
private:
    std::size_t limit_;
    std::uint64_t next_{1};
    std::map<std::uint32_t, Request> rows_;
};

// Body policy and coat choice have independent latest-wins sequences. Sharing
// the actor pin does not authorize one policy to supersede the other's intent.
template<class Owner>
class RequestChannels final {
public:
    explicit RequestChannels(std::size_t limit) : body_(limit), coat_(limit) {}
    RequestLedger<Owner>& body() { return body_; }
    RequestLedger<Owner>& coat() { return coat_; }
    const RequestLedger<Owner>& body() const { return body_; }
    const RequestLedger<Owner>& coat() const { return coat_; }
    void clear() { body_.clear(); coat_.clear(); }
    void eraseOwner(std::uint32_t id, std::uint64_t owner) {
        body_.eraseOwner(id, owner); coat_.eraseOwner(id, owner);
    }
private:
    RequestLedger<Owner> body_, coat_;
};

}
