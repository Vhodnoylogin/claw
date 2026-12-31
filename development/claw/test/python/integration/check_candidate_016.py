"""Cross-check RC1 evidence against the scenario builders and optionally the two .7z files.

This does not run Skyrim or rescore a test using only its summary.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
VR = HERE.parents[3] / "claw vr/test/components/vr-body"
REPORT = HERE.parents[1] / "resources/compatibility/rc1-016.json"
SELECTION = VR.parents[1] / "resources/inspection/vr-addon/player-selection-016.json"
sys.path[:0] = [str(HERE), str(VR)]

import compatibility_016 as compat
import interaction_scene
from qualification_016 import require
import reach_scene
import sex_dispatch
import source_016 as source
import training_016
import turn_response
import view_cycles


def scenarios(ed):
    yield "rc1gr-manager", compat.manager_case(ed, "gr")
    yield "rc1mt-off", compat.appearance_case(ed, True)
    yield "rc1ey-current", training_016.scenario(ed)
    if ed == "se":
        yield "rc1", turn_response.scenario()
        yield "rc1ob-check", source.hosts(ed)
        for name in ("rc1ng-stock", "rc1ng-repeat"):
            yield name, source.wild_after_load()
        yield "rc1mt-stock", compat.default_moonlight_se()
        return
    yield "rc1mt-manager", compat.manager_case(ed, "mt")
    yield "rc1ng-check", source.hosts(ed)
    yield "rc1ng-reload", source.vr_reload()
    yield "rc1-reach", reach_scene.scenario()
    for sex in ("male", "female"):
        yield "rc1-" + sex, sex_dispatch.scenario("rc1", sex)
    for mode in ("repeat", "wolf", "human"):
        yield "rc1-" + mode, view_cycles.scenario(mode)
    for mode in ("cbpc", "reactivate"):
        yield "rc1cb-" + mode, interaction_scene.scenario(mode)
    yield "rc1npc-npc", interaction_scene.scenario("npc")


def check(report, selection, archives=None):
    pair = report["packages"]
    expected = {a["name"]: a["sha256"] for a in selection["archives"]}
    require(len(pair) == 2 and {k: v["sha256"] for k, v in pair.items()} == expected, "Archive pair changed")
    for name, digest in expected.items():
        if archives is not None:
            data = (archives / name).read_bytes()
            require(len(data) == pair[name]["bytes"] and sha256(data).hexdigest() == digest, name)
    plugins = {name.lower(): digest for archive in pair.values() for name, digest in archive["plugins"].items()}
    require(set(plugins) == {"claw.esp", "claw - vr body.esp"}
            and all(len(item["plugins"]) == 1 for item in pair.values()), "Plugin inventory")
    seen = set()
    for ed in ("se", "vr"):
        result = report["editions"][ed]
        runs, profiles = result["runs"], result["profiles"]
        specs = dict(scenarios(ed))
        require(set(runs) == set(specs) and {r["profile"] for r in runs.values()} == set(profiles), ed)
        require(sum(r["steps"] for r in runs.values()) == result["steps"], "Step count")
        for name, spec in specs.items():
            data = json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()
            row = runs[name]
            require(row["steps"] == len(spec["steps"]) and row["scenarioSha256"] == sha256(data).hexdigest(),
                    "Scenario changed since RC1: " + name)
        for row in [*runs.values(), *result["excluded"]]:
            require(row["run"] not in seen, "Repeated session ID")
            seen.add(row["run"])
        require(result["requests"] == len(runs) + len(result["excluded"]), "Request count")
        for name, profile in profiles.items():
            order = [p.lower() for p in profile["enabledPlugins"] if p.lower().startswith("claw")]
            expected_order = ["claw.esp"] if ed == "se" else ["claw.esp", "claw - vr body.esp"]
            require(order == expected_order, name)
            for esp in order:
                package, = [m for m in profile["modsHighestPriorityFirst"] if m in result["winnerHashes"][esp]]
                info = result["packages"][package]
                require(info["sha256"] == expected[info["archive"]]
                        and result["winnerHashes"][esp][package] == plugins[esp], name)
        require(runs["rc1mt-off"]["outcome"] == "diagnostic-appearance-disabled"
                and runs["rc1mt-" + ("stock" if ed == "se" else "manager")]["outcome"] == "incompatible-default",
                "Do not count the Moonlight control as a supported default")
    vr = report["editions"]["vr"]
    require(set(selection["results"]) == {"male", "female"}, "Missing player sex")
    for sex, case in selection["results"].items():
        run = vr["runs"]["rc1-" + sex]
        require(run["run"] == case["run"] and run["checks"]["frames"] == case["frames"]
                and run["checks"]["shapes"] == case["allShapes"], "Body selection " + sex)
    require(vr["playerTemplate"]["sha256"] == selection["hashes"][
        "meshes/actors/character/character assets/1stperson_werewolf_hands.nif"], "Different VR template")
    return len(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, help="Folder containing the exact matched release archives")
    args = parser.parse_args()
    count = check(json.loads(REPORT.read_bytes()), json.loads(SELECTION.read_bytes()), args.archives)
    print(f"RC1 evidence consistent for {count} distinct requests including exclusions")
    if args.archives:
        print("Both archive SHA-256 values match")
