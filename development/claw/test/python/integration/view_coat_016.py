"""Compare an unmodified colour source with scripted SKSE tint edits in a disposable world."""
from copy import deepcopy
import json
from statistics import median

import height_016
from compatibility_016 import papyrus
from qualification_016 import require

PLAYER = {"form": "0x00000014"}
BASE = "0x00000007"
DARK = 0xff462619 - 2**32
HAIR = "0x000A0431"


def sample(phase):
    return [
        papyrus(phase + " skin", "Game", "GetTintMaskColor", [6, 0]),
        papyrus(phase + " hair", "ActorBase", "GetHairColor", [], BASE),
        *[papyrus(phase + " " + fn, "CLAWDistributionNative", fn, [PLAYER])
          for fn in ("GetAppearanceStatus", "GetAppliedCoatPattern", "GetCoatSurfaceAudit")],
    ]


def scenario(edit):
    spec = height_016.scenario(True)
    steps = spec["steps"]
    names = [s["name"] for s in steps]
    cast = names.index("cast-vanilla-beast-form-once")
    guard = names.index("guard1")
    level = names.index("level pose")
    changes = [
        papyrus("dark", "Game", "SetTintMaskColor", [DARK, 6, 0]),
        papyrus("auburn", "ActorBase", "SetHairColor", [{"form": HAIR}], BASE),
        papyrus("apply skin", "Game", "UpdateTintMaskColors", []),
        papyrus("apply hair", "Game", "UpdateHairColor", []),
    ] if edit else []
    result = (steps[:guard] + sample("baseline") + changes + steps[guard:cast] + sample("changed")
              + steps[cast:level] + sample("wolf") + steps[level:names.index("chin-up pose")]
              + sample("later") + steps[names.index("active-vanilla-werewolf-timer"):] + sample("returned"))
    if not edit:
        for step in steps[names.index("standing pose"):names.index("chin-up-again pose")]:
            if step["name"].endswith(" contacts"):
                continue
            if step["name"].endswith(" inventory"):
                step["args"]["request"]["selection"]["nodes"] = list(height_016.bust.headset_pose.BONES.values())
            result.append(step)
    spec["steps"] = result
    return spec


def human_motion(data):
    pose = height_016.bust.headset_pose
    output = {}
    for name, _, _ in height_016.POSES[4:9]:
        samples = []
        for i in range(3):
            k = f"{name} {i} "
            item = data[k + "inventory"]["result"]
            require(item["actor"]["form"] == 20 and not item["truncated"], k)
            row = pose.geometry_window(data[name + " heading"]["returned"],
                                       data[k + "before"], item["geometry"], data[k + "after"])
            if row:
                samples.append(row)
        require(samples, "Unstable camera at " + name)
        output[name] = {key: median(row[key] for row in samples) for key in samples[0]}
    return output


def analyze(folder, edit):
    spec = scenario(edit)
    result = height_016.bust.sex_dispatch.analyze_scenario(folder, spec, "female")
    data = {s["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
            for i, s in enumerate(spec["steps"])}
    phases = {}
    for phase in ("baseline", "changed", "wolf", "later", "returned"):
        def value(key):
            return data[phase + " " + key]["returned"]
        phases[phase] = dict(skin=value("skin"), hair=value("hair")["formId"],
                             appearance=value("GetAppearanceStatus"), pattern=value("GetAppliedCoatPattern"))
    if edit:
        require(phases["changed"]["skin"] == DARK and phases["changed"]["hair"].upper() == HAIR.upper(),
                "The test colour was not applied before transformation")
    else:
        result["humanMotion"] = human_motion(data)
    result["phases"] = phases
    return result


def material_scenario():
    from coat_check_016 import audit
    spec = scenario(True)
    steps = spec["steps"]
    for phase in ("later", "wolf"):
        index = next(i for i, step in enumerate(steps) if step["name"] == phase + " GetCoatSurfaceAudit")
        steps[index:index+1] = list(audit("material " + phase))
    by_name = {step["name"]: step for step in steps}

    def repeat(key):
        row = deepcopy(by_name[key])
        row["name"] = "repeat " + key
        return row

    timer = repeat("active-vanilla-werewolf-timer")
    timer["name"] = "first timer ended"

    timer["assert"][-1]["equals"] = False

    human = repeat("time 0.3605")
    human["name"] = "human settled before second cast"
    human["assert"][-1]["min"] = 0.369
    steps.extend((human, timer))
    steps.extend(repeat(key) for key in ("guard1", "guard2", "guard3"))
    steps.append(repeat("cast-vanilla-beast-form-once"))
    ready = repeat("human return")
    ready["name"] = "repeat wolf ready"
    ready["assert"][-1]["equals"] = 2
    steps.append(ready)
    settle = repeat("time 0.3605")
    settle["assert"][-1]["min"] = 0.375
    steps.append(settle)
    steps.extend(audit("material repeat"))
    for key in ("active-vanilla-werewolf-timer", "observed-positive-game-days",
                "observed-positive-normal-expiry", "advance-only-disposable-wolf-expiry",
                "human return", "returned sex"):
        steps.append(repeat(key))
    return spec


def audit_materials(folder):
    from coat_check_016 import steps_by_name, TEXTURES
    from qualification_016 import normalize
    spec = material_scenario()
    # Keep the full transition verdict separate from subsequent material observations.
    result = dict(run=folder.name, steps=len(spec["steps"]))
    try:
        height_016.bust.sex_dispatch.analyze_scenario(folder, spec, "female")
    except ValueError as error:
        result["transitionFailure"] = str(error)
    data = steps_by_name(folder, spec)
    require(data["changed skin"]["returned"] == DARK and
            data["changed hair"]["returned"]["formId"].upper() == HAIR.upper(), "Colour input")
    last = -1
    for phase in ("wolf", "later", "repeat"):
        prefix = "material " + phase + " "
        chunks = data[prefix + "GetCoatSurfaceAuditChunks"]["returned"]
        audit = json.loads("".join(chunks))
        require(audit["schema"] == 1 and audit["leaseRootCurrent"] and 0 <= audit["ageMs"] < 2000
                and int(audit["sample"]) > last, "Stale sample")
        last = int(audit["sample"])
        surfaces = [row for row in audit["surfaces"] if row["managed"]]
        require(len(surfaces) == len(TEXTURES) and
                {row["name"].casefold() for row in surfaces} == TEXTURES.keys(), "Surface roster")
        paths = {}
        for row in surfaces:
            path = normalize(row["diffusePath"])
            require(path == normalize(row["diffuseResource"]) and row["healthyLease"] and
                    row["ownMaterial"] and row["ownDiffuse"], "Material mismatch")
            paths[row["name"]] = path
        result[phase] = dict(paths=paths, sample=last, decision=audit.get("coatDecision"))
    result["humanRestored"] = data["player sex"]["actor"] == data["repeat returned sex"]["actor"]
    require(result["wolf"]["paths"] == result["later"]["paths"], "Coat changed")
    result["changedOnRepeat"] = sorted(k for k, path in result["wolf"]["paths"].items()
                                       if result["repeat"]["paths"][k] != path)
    return result
