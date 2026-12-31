"""Validate RC2 receipts against scenario sources and the candidate files, without launching Skyrim."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import bust_016 as bust
import coat_check_016 as coat
import interaction_scene
import ostim_016 as ostim
from qualification_016 import require
import sex_dispatch
import turn_response

EVIDENCE = Path(__file__).resolve().parents[2] / "resources/compatibility"


def scenarios(edition):
    if edition == "se":
        yield "3ba-turns", turn_response.scenario()
        yield "3ba-early", coat.scenario("se")
        yield "3ba", coat.scenario("se", settled=True)
        yield "himbo", coat.scenario("se", male=True)
    else:
        yield "coat", coat.scenario("vr")
        for sex in ("male", "female"):
            yield sex, sex_dispatch.scenario("rc2", sex)
            yield "ostim-" + sex, ostim.scenario(sex)
        for size in (0, 1):
            yield f"cbbe-{size}", bust.scenario(float(size))
        for mode in ("cbpc", "reactivate", "npc"):
            yield mode, interaction_scene.scenario(mode)
    yield "base", coat.scenario(edition)


def verify_profiles(edition, data, pair):
    plugins = {k.lower(): (n, h) for n, package in pair.items()
               for k, h in package["plugins"].items() if edition == "vr" or k.lower() == "claw.esp"}
    for name, profile in data["profiles"].items():
        active = [x.lower() for x in profile["enabledPlugins"] if x.lower().startswith("claw")]
        require(active == list(plugins), "Unexpected plugin order " + name)
        mods = profile["modsHighestPriorityFirst"]
        require(len(mods) == len(set(mods)) and set(mods) <= data["packages"].keys() | data["dependencies"].keys(),
                "Unidentified provider " + name)
        installed = [k for k in mods if k in data["packages"]]
        require(len(installed) == len(plugins), "Missing package " + name)
        for esp, (n, h) in plugins.items():
            supplier, = set(installed) & data["winnerHashes"][esp].keys()
            package = data["packages"][supplier]
            require(package["archive"] == n and package["sha256"] == pair[n]["sha256"]
                    and data["winnerHashes"][esp][supplier] == h, "Wrong installation " + name)
        # The VR plugin supplies the same distribution DLL path as the core.
        expected = sum(data["packages"][k]["verifiedMembers"] for k in installed) - int(edition == "vr")
        require(expected == profile["productFiles"], "Unexpected overlap in " + name)
        dll = data["winnerHashes"]["skse/plugins/clawdistribution.dll"].get(installed[0])
        require(dll, "Wrong DLL priority " + name)
        for case, run in data["runs"].items():
            if run["profile"] != name:
                continue
            require(run["distributionSha256"] == dll, "Wrong VFS DLL " + case)
            if edition == "vr":
                option = "0.0.1" if case in ("cbpc", "reactivate") else "0.0.0"
                require(data["packages"][installed[0]]["options"] == [option], "VR option " + case)


def verify_coats(runs, standard):
    for key in (standard, "base"):
        values = runs[key]["checks"]["coat"]
        require(values["surfaces"] == 13 and values["generations"][0] < values["generations"][1]
                and values["fallback"] == (key == "base"), "Missing material check " + key)
        if key == "base":
            require(values["privateSurfaces"] == [0, 0] and values["variation"] == [None, None]
                    and values["body"].endswith("/elegant/playerbody.dds"), "Incorrect base fallback")
        else:
            a, b = values["variation"]
            require(a is not None and a == b and values["privateSurfaces"] == [13, 13]
                    and values["body"].endswith("/timber/body.dds"), "Changed coat " + key)


def verify_vr(data):
    runs = data["runs"]
    verify_coats(runs, "coat")
    for first, second in (("male", "female"), ("ostim-male", "ostim-female"),
                          ("cbbe-0", "cbbe-1"), ("cbpc", "reactivate")):
        require(all(runs[first][key] == runs[second][key] for key in ("profile", "vfsSha256")),
                "Different installations " + first + " / " + second)
    for sex, count in (("male", 22), ("female", 21)):
        require(runs[sex]["checks"]["sex"] == sex and runs[sex]["checks"]["visible"] == 10,
                "VR body selection " + sex)
        for name in (sex, "ostim-" + sex):
            obs = runs[name]["checks"]
            require(obs["humanRestored"] and obs["shapes"] == count and len(obs["frames"]) == 5
                    and obs["frames"] == sorted(set(obs["frames"])), "VR inventory " + name)
        obs = runs["ostim-" + sex]["checks"]
        require(obs["assignedSex"] == sex and obs["api"] == f"0x{ostim.OSTIM_VERSION:08X}"
                and obs["quest"] == ostim.MANAGER and obs["idle"] == list(ostim.STAGES)
                and obs["aaModCount"] == 0 and obs["aaCrc"] == ostim.FNIS_CRC, "Idle OStim " + sex)
    control_height = runs["cbbe-0"]["checks"]["poses"]["0"]["medians"]["cameraHeight"]
    for size in (0, 1):
        obs = runs[f"cbbe-{size}"]["checks"]
        require(all(obs["morph"][key] == size for key in
                    ("human source", "wolf source", "wolf output", "wolf readback"))
                and obs["morph"]["human output"] == 0
                and obs["humanRestored"] and set(obs["poses"]) == set(map(str, bust.POSES)), "Morph")
        for p, v in obs["poses"].items():
            require(len(set(v["frames"])) >= 3 and abs(v["medians"]["worldPitchDegrees"] + int(p)) < 3
                    and v["medians"]["cameraHeight"] == control_height,
                    "Pose " + p)
    pair = data["vertexComparison"]
    require(pair["samples"] == sum(map(len, bust.POINTS.values())) and 0 <= pair["maxErrorGU"] < .0001
            and pair["maxDisplacementGU"] > 5 and pair["triSha256"] in data["winnerHashes"][bust.TRI_PATH].values(),
            "Different VR geometry")
    for name, turns in (("cbpc", 1), ("reactivate", 2)):
        obs = runs[name]["checks"]
        require(len(obs["controls"]) == 5 * turns and all(c >= 0 and (c > 0) == (i % 5 in (1, 3))
                for i, c in enumerate(obs["controls"])), "Touch controls " + name)
    counts = runs["reactivate"]["checks"]["counts"]
    require(counts[1::2] == [0, 0] and len(counts) == 4 and min(counts[::2]) > 0, "Human contacts")
    repeat = runs["reactivate"]["checks"]["calibration"]
    require({"0 human return", "1 human return"} <= repeat.keys() and len(repeat["human initial"]) == 6
            and repeat["0 wolf"] == repeat["1 wolf"] and repeat["0 wolf"]["bodySize"] > repeat["human initial"]["bodySize"]
            and all(v == repeat["human initial"] for k, v in repeat.items() if "human" in k), "Restoration")
    npc = runs["npc"]["checks"]
    movement = npc["heldDeltaY"]
    require(npc["observedModules"] == ["activeragdoll.dll", "clawdistribution.dll", "higgs_vr.dll"]
            and npc["grip"] == [False] * 4 + [True] * 3 + [False] * 2, "NPC capture or release")
    require(npc["holds"] == 3 and movement["wand"] * movement["head"] > 0
            and abs(movement["head"]) > abs(movement["pelvis"]), "NPC did not follow grip")
    for name, expected in (("cbpc", 5), ("reactivate", 10), ("npc", 9)):
        tracking = runs[name]["checks"]["tracking"]
        require(0 <= tracking["maxWandErrorGU"] < .01 and len(tracking["rightWandToHmdGU"]) == expected,
                "Unconfirmed hand motion " + name)
        if name != "npc":
            counts = tracking["samplesInScoringWindows"]
            require(len(counts) == expected and min(counts) >= 1, "Missing tracked hold")
            distances = tracking["rightWandToHmdGU"]
            for offset in range(0, expected, 5):
                holds = distances[offset:offset + 5]
                require(max(holds[1::2]) < min(holds[::2]), "No far/near separation " + name)


def check(report, archives=None):
    files = json.loads((EVIDENCE / "ostim-files-016.json").read_bytes())["0.16.0-rc2"]
    pair = report["packages"]
    require(report["candidate"] == "0.16.0-rc2" and len(pair) == 2
            and {n: p["sha256"] for n, p in pair.items()} == files["archives"], "Different RC2 archives")
    require(all(len(p["plugins"]) == 1 for p in pair.values()) and
            {n for p in pair.values() for n in p["plugins"]} == {"CLAW.esp", "CLAW - VR Body.esp"}, "ESP inventory")
    if archives:
        for name, info in pair.items():
            raw = (archives / name).read_bytes()
            require(len(raw) == info["bytes"] and sha256(raw).hexdigest() == info["sha256"], name)
    seen = set()
    for ed in ("se", "vr"):
        data = report["editions"][ed]
        runs = data["runs"]
        specs = dict(scenarios(ed))
        require(runs.keys() == specs.keys() and sum(v["steps"] for v in runs.values()) == data["steps"]
                and len(runs) + len(data["excluded"]) == data["requests"], "Case inventory " + ed)
        for name, spec in specs.items():
            row = runs[name]
            digest = sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            require(row["scenarioSha256"] == digest and row["steps"] == len(spec["steps"])
                    and row["pluginsSha256"] == data["profiles"][row["profile"]]["sourceOrdersSha256"]["plugins.txt"]
                    and row["game"] == data["version"] and row["restoredPaths"] > 0, "Scenario mismatch " + name)
        for row in [*runs.values(), *data["excluded"]]:
            key = row.get("run") or row.get("admission")
            require(key and key not in seen, "Missing or reused session")
            seen.add(key)
        verify_profiles(ed, data, pair)
    se = report["editions"]["se"]["runs"]
    verify_coats(se, "3ba")
    verify_coats(se, "himbo")
    require(se["himbo"]["checks"]["coat"]["head"].endswith("/valleybrown/head.dds"), "Regional colour")
    require(se["3ba-early"]["outcome"] == "early-material-read", "Early sample needs a separate result")
    for key in ("3ba-turns", "himbo"):
        row = se[key]["checks"]
        require(len(row["turns"]) == 4 and row["afterTurnSamples"] == 40, "Missing FSMP motion " + key)
        for turn in row["turns"]:
            require(abs(turn["observedSpineDelta"] - turn["requestedDelta"]) < 22.5,
                    "Unobserved parent movement " + key)
    verify_vr(report["editions"]["vr"])
    return len(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path)
    args = parser.parse_args()
    count = check(json.loads((EVIDENCE / "rc2-016.json").read_bytes()), args.archives)
    print(f"Verified RC2 receipts for {count} distinct requests including exclusions")
    if args.archives:
        print("Both archive SHA-256 values match")
