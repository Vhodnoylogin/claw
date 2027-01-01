#include "claw/VRBeastView.h"
#undef NDEBUG
#include <cassert>
#include <limits>
#include <map>
#include <string>
#include <vector>

namespace {
using View = claw::vr::BeastView;
using enum View::Result;

struct Settings {
    std::map<std::string, double> values{
        {"headAboveDistance", 13}, {"headInFrontDistance", 10}, {"bodySize", 1},
        {"lockHeightToBody", 0}, {"enableHead", 1}, {"enableBody", 1},
        {"lockHmdToBody", 0}, {"lockPosition", 0}, {"disableVrik", 0}, {"recalibrateMode", 0},
        {"playerHeight", 4}, {"vrScale", 70}, {"nearClipDistance", 13}};
    std::vector<std::string> writes;
    std::string declined;
    unsigned remaining{};
    double getSettingDouble(const char* name) const { return values.at(name); }
    void setSettingDouble(const char* name, double value) {
        const std::string key(name);
        assert(key == "bodySize" || key == "headInFrontDistance" ||
               key == "headAboveDistance" || key == "lockHeightToBody");
        writes.push_back(key);
        if (declined == key && remaining) { --remaining; return; }
        values.at(key) = value;
    }
};

void repeatAndPause() {
    Settings api;
    const auto human = api.values;
    for (int i = 0; i < 8; ++i) {
        View view;
        api.writes.clear();
        assert(view.update(api, true) == unchanged && api.writes.empty());
        assert(view.update(api, false) == applied);
        assert(api.values.at("bodySize") == 1.10 && api.values.at("lockHeightToBody") == 0);
        assert(api.values.at("headInFrontDistance") == 4 && api.values.at("headAboveDistance") == 17);
        for (int n = 0; n < 300; ++n) assert(view.update(api, false) == unchanged);
        assert(api.writes.size() == 3);
        assert(view.update(api, true) == restored && api.values == human);
        assert(api.writes[3] == "headAboveDistance");
        assert(view.update(api, false, 128) == applied);
        assert(view.update(api, false, 98) == unchanged && api.values["headAboveDistance"] == 12 && api.values["headInFrontDistance"] == 3);
        assert(view.update(api, false, 68) == unchanged && api.values["headInFrontDistance"] == 2 && api.values["headAboveDistance"] == 7);
        assert(view.update(api, false, 128) == unchanged && api.values["headInFrontDistance"] == 4);
        assert(view.update(api, true) == restored && api.values == human);
        assert(view.update(api, true) == unchanged);
        assert(view.update(api, false) == applied);
        assert(view.restore(api) == restored && api.values == human);
        assert(view.restore(api) == unchanged);
    }
}

void menuProtection() {
    using namespace std::chrono_literals;
    using Guard = claw::vr::ViewMenuGuard;
    Settings api;
    Guard guard;
    View view;
    auto human = api.values;
    auto now = Guard::Clock::time_point{};
    auto tick = [&](const std::string& name) {
        return view.update(api, guard.suspended([&](const char* menu) { return name == menu; }, now));
    };
    assert(tick("HUD Menu") == applied);
    const auto wolf = api.values;
    assert(tick("Pause Menu") == unchanged && api.values == wolf);
    for (auto menu : {"Journal Menu", "CalibrationOptionMenu", "MessageBoxMenu",
                      "RaceSex Menu", "Loading Menu", "Main Menu"}) {
        assert(tick(menu) == restored && api.values == human);
        assert(tick("MessageBoxMenu") == unchanged && api.values == human);
        assert(tick("HUD Menu") == unchanged);
        now += 249ms;
        assert(tick("HUD Menu") == unchanged && api.values == human);
        now += 1ms;
        assert(tick("HUD Menu") == applied && api.values == wolf);
    }
    assert(tick("Journal Menu") == restored);
    api.values["bodySize"] = human["bodySize"] = .9;
    assert(tick("HUD Menu") == unchanged);
    now += 300ms;
    assert(tick("HUD Menu") == applied);
    assert(api.values["bodySize"] == .9 * 1.1);
    assert(view.release(api) == restored && api.values == human);
}

void userSettings() {
    Settings api;
    View view;
    api.values["bodySize"] = 1.9;
    api.values["headInFrontDistance"] = 19;
    api.values["headAboveDistance"] = 24;
    const auto human = api.values;
    assert(view.update(api, false) == applied);
    assert(api.values["bodySize"] == 2 && api.writes.size() == 1);
    assert(view.update(api, true) == restored && api.values == human);
    api.values["bodySize"] = 0.95; // MCM adjustment while suspended.
    const auto edited = api.values;
    assert(view.update(api, false) == applied);
    assert(api.values["bodySize"] == 0.95 * 1.10);
    assert(view.restore(api) == restored && api.values == edited);
}

void noTakeover() {
    for (const auto* key : {"headAboveDistance", "lockHeightToBody", "lockHmdToBody", "recalibrateMode", "enableHead"}) {
        Settings api;
        View view;
        auto expected = api.values;
        assert(view.update(api, false) == applied);
        api.values[key] = expected[key] = key == std::string("enableHead") ? 0 : 1;
        assert(view.update(api, false) == relinquished && api.values == expected);
        assert(view.update(api, false) == unchanged && api.values == expected);
    }
    for (auto key : {"lockHeightToBody", "lockPosition", "lockHmdToBody", "disableVrik", "recalibrateMode"}) {
        Settings api;
        api.values[key] = 1;
        assert(View{}.update(api, false) == unavailable && api.writes.empty());
    }
    for (const auto value : {0., -1., 2.01, std::numeric_limits<double>::quiet_NaN()}) {
        Settings api;
        api.values["bodySize"] = value;
        assert(View{}.update(api, false) == unavailable && api.writes.empty());
    }
}

void refusedWrite() {
    for (const auto* key : {"bodySize", "headInFrontDistance", "headAboveDistance"}) {
        Settings api;
        const auto human = api.values;
        api.declined = key;
        api.remaining = 1;
        View view;
        assert(view.update(api, false) == relinquished && api.values == human);
        assert(view.update(api, false) == unchanged);
        View next;
        assert(next.update(api, false) == applied);
        api.remaining = 1;
        assert(next.restore(api) == restored && api.values == human);
        assert(next.update(api, false) == applied);
        api.remaining = 3;
        assert(next.restore(api) == restoreFailed && api.remaining == 1);
        for (const auto& [name, value] : human)
            if (name != key) assert(api.values.at(name) == value);
        assert(next.update(api, false) == restored && api.values == human);
        assert(next.update(api, false) == unchanged);
        assert(next.release(api) == unchanged);
        assert(next.update(api, false) == applied);
        api.remaining = 4;
        assert(next.release(api) == restoreFailed);
        assert(next.update(api, false) == restoreFailed);
        assert(next.release(api) == restored && api.values == human);
        assert(next.update(api, false) == applied);
        assert(next.release(api) == restored && api.values == human);
    }
}
} // namespace

int main() {
    repeatAndPause();
    menuProtection();
    userSettings();
    noTakeover();
    refusedWrite();
}
