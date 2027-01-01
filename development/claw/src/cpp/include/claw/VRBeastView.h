#pragma once

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstddef>

namespace claw::vr {

// SkyUI hosts MCM in the journal. VRIK can save on each control change
// and the calibration spell uses a message box. Let its response run after
// dismissal before taking a fresh baseline. A plain pause is not a trigger.
class ViewMenuGuard {
public:
    using Clock = std::chrono::steady_clock;

    template<class IsOpen>
    bool suspended(IsOpen open, Clock::time_point now = Clock::now()) {
        if (open("Journal Menu") || open("MessageBoxMenu") || open("CalibrationOptionMenu") ||
            open("RaceSex Menu") || open("Main Menu") || open("Loading Menu")) {
            wasOpen_ = true;
            return true;
        }
        if (wasOpen_) {
            resume_ = now + std::chrono::milliseconds(250);
            wasOpen_ = false;
        }
        return now < resume_;
    }

private:
    Clock::time_point resume_{};
    bool wasOpen_{};
};

// A single validated player rig owns the temporary values. VRIK's settings are
// process-wide. A global restore would also undo unrelated changes by other mods.
class BeastView {
public:
    enum class Result { unchanged, applied, restored, unavailable, relinquished, restoreFailed };

    template<class Provider>
    Result update(Provider& api, bool suspend, double height = 0) {
        if (declined_ || suspend) return restore(api);
        const bool free = api.getSettingDouble("lockHmdToBody") == 0 &&
            api.getSettingDouble("lockPosition") == 0 &&
            api.getSettingDouble("disableVrik") == 0 &&
            api.getSettingDouble("enableBody") == 1 &&
            api.getSettingDouble("enableHead") == 1 &&
            api.getSettingDouble("recalibrateMode") == 0;
        if (active_) {
            if (free && read(api) == applied_) {
                const auto next = fit(original_, height);
                for (std::size_t i : {1U, 2U}) {
                    if (next[i] == applied_[i]) continue;
                    if (api.getSettingDouble(keys[i]) != applied_[i]) return relinquish(api);
                    api.setSettingDouble(keys[i], next[i]);
                    if (api.getSettingDouble(keys[i]) != next[i]) return relinquish(api);
                    applied_[i] = next[i];
                    changed_[i] = next[i] != original_[i];
                }
                return Result::unchanged;
            }
            return relinquish(api);
        }

        original_ = read(api);
        const auto [size, front, above, heightLock] = original_;
        // A missing setting reads as zero. Check all ranges before the first
        // write. Leave another mod's active camera lock or animation alone.
        if (!(size >= 0.5 && size <= 2.0 && front >= 2 && front <= 20 &&
              above >= 2 && above <= 24 && heightLock == 0 && free)) {
            declined_ = true;
            return Result::unavailable;
        }
        // Adjust the body relative to the tracked camera, never headset height.
        // Neither playerHeight nor vrScale may be used as transient settings.
        applied_ = fit(original_, height);
        active_ = true;
        for (std::size_t i = 0; i < keys.size(); ++i) {
            if (applied_[i] == original_[i]) continue;
            if (api.getSettingDouble(keys[i]) != original_[i]) return relinquish(api);
            api.setSettingDouble(keys[i], applied_[i]);
            if (api.getSettingDouble(keys[i]) != applied_[i]) return relinquish(api);
            changed_[i] = true;
        }
        return read(api) == applied_ ? Result::applied : relinquish(api);
    }

    template<class Provider>
    Result restore(Provider& api) {
        if (!active_) return Result::unchanged;
        bool displaced = false;
        bool failed = false;
        // Restore only owned changes in reverse order.
        for (std::size_t i = keys.size(); i-- > 0;) {
            if (!changed_[i]) continue;
            if (api.getSettingDouble(keys[i]) != applied_[i]) {
                displaced = true;
            } else {
                api.setSettingDouble(keys[i], original_[i]);
                // Retry once only if the setter left our exact value intact.
                if (api.getSettingDouble(keys[i]) == applied_[i])
                    api.setSettingDouble(keys[i], original_[i]);
                const auto current = api.getSettingDouble(keys[i]);
                if (current == applied_[i]) {
                    failed = true;
                    continue; // Keep only an outstanding, still-owned value.
                }
                if (current != original_[i]) displaced = true;
            }
            changed_[i] = false;
        }
        active_ = failed;
        if (failed || displaced) declined_ = true;
        if (failed) return Result::restoreFailed;
        return displaced ? Result::relinquished : Result::restored;
    }

    // Never take a failed restoration as the baseline for another wolf.
    template<class Provider>
    Result release(Provider& api) {
        const auto result = restore(api);
        if (!active_) declined_ = false;
        return result;
    }

private:
    static constexpr std::array keys{"bodySize", "headInFrontDistance", "headAboveDistance", "lockHeightToBody"};
    using Values = std::array<double, keys.size()>;
    Values original_{}, applied_{};
    std::array<bool, keys.size()> changed_{};
    bool active_{}, declined_{};

    static Values fit(Values original, double height) {
        auto [size, front, above, heightLock] = original;
        // Higher vertical separation pushes the torso backwards as the
        // neck rotates. Reduce standing offset without moving the low endpoint.
        const double drop = height > 0 ? std::clamp((128.0 - height) / 60.0, 0.0, 1.0) : 0;
        if (front <= 12 && above <= 23) {
            front = std::max(2.0, front - 6.0 - std::round(drop * 8) / 4);
            above = 17.0 - std::round(drop * 20) / 2;
        } else above = std::max(23.0, above);
        return {std::min(2.0, size * 1.10), front, above, heightLock};
    }

    template<class Provider>
    static Values read(Provider& api) {
        Values result{};
        for (std::size_t i = 0; i < keys.size(); ++i) result[i] = api.getSettingDouble(keys[i]);
        return result;
    }
    template<class Provider>
    Result relinquish(Provider& api) {
        declined_ = true;
        return restore(api) == Result::restoreFailed ? Result::restoreFailed : Result::relinquished;
    }
};
} // namespace claw::vr
