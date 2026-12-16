"""Check player colour changes from three owned CLAW VR lifecycle captures.

Use the stock Nord, a skin-only change and a hair-only change, in that order.
Each capture is from a fresh disposable session, so runtime handles need only
match within the session. Verify the live session and mirror receipts separately.
"""
import argparse
import json
import math
from pathlib import Path

from gaze_sweep import require


def colours(audit):
    require(audit["schema"] == 1 and 0 <= audit["ageMs"] <= 2000, "Stale human audit")
    skin, hair = set(), set()
    for row in audit["surfaces"]:
        name = row["name"].casefold()
        path = (row.get("diffusePath") or "").replace("\\", "/").casefold()
        if name == "3ba" and row["feature"] == 5 and path.endswith("/femalebody_1.dds"):
            channel = skin
        elif name.startswith("hair") and row["feature"] == 6:
            channel = hair
        else:
            continue
        tint = row["tint"]
        require(isinstance(tint, list) and len(tint) == 3 and
                all(type(c) in (int, float) and math.isfinite(c) for c in tint), "Invalid RGB")
        channel.add(tuple(tint))
    require(len(skin) == len(hair) == 1, "Expected one skin and one hair colour")
    return {"skin": skin.pop(), "hair": hair.pop()}


def materials(audit, state):
    require(audit["schema"] == 1 and 0 <= audit["ageMs"] <= 2000
            and audit["leaseRootCurrent"] is True, "Stale player materials")
    require(state["override"] == "" and state["effective"] == audit["coatDecision"]["pattern"],
            "Manual selection or stale pattern")
    paths = {}
    for row in audit["surfaces"]:
        if not row["managed"]:
            continue
        name = row["name"].casefold()
        path = row["diffusePath"].replace("\\", "/").casefold()
        require(path.startswith("textures/diverseelegantwerewolves/")
                and row["diffuseResource"].replace("\\", "/").casefold() == path, "Resource mismatch")
        require(name not in paths and row["healthyLease"] and row["ownDiffuse"] and row["tracked"],
                "Duplicate or unowned surface")
        paths[name] = path
    require(len(paths) == 13 and {"body", "head", "body_clawchest", "fur_arms",
                                 "fur_chest", "fur_belly"} <= paths.keys(), "Unexpected surface roster")
    return {"generation": audit["modelGeneration"], "pattern": state["effective"], "paths": paths}


def contrast(base, skin, hair):
    result = []
    for m in (base, skin, hair):
        for phase in ("before", "after"):
            actor = m["trial-" + phase + "-topology-raw"]["sample"]
            require((actor["actor"], actor["base"], actor["sex"], actor["race"]) ==
                    (20, 7, 1, 0xCDD84), "Wrong actor")
            require(actor["runtimeHandle"] == m["human-state"]["incarnation"]["runtimeHandle"],
                    "Player handle changed")
        require(m["assessment"]["naturalReturnObserved"] and m["assessment"]["humanCleanupPassed"],
                "No confirmed human return")
        require(m["human-source-high"] == base["human-source-high"] and
                m["wolf-coefficients"] == base["wolf-coefficients"], "Morph drift")
        first, last = (materials(m[phase + "-materials"], m[phase + "-coat-state"])
                       for phase in ("wolf", "trial"))
        require(m["wolf-materials"]["sample"] != m["trial-materials"]["sample"] and
                first == last, "Need two distinct, matching samples")
        result.append(first)

    before = colours(skin["origin-materials"])
    require(before == colours(hair["origin-materials"]), "Different initial palette")
    for record, m, key in zip(result[1:], (skin, hair), ("skin", "hair")):
        target = colours(m["tinted-materials"])
        changed = {k for k in before if math.dist(before[k], target[k]) > .005}
        require(changed == {key}, "Source change not isolated")
        require(m["source-before-color"]["override"] == m["source-after-color"]["override"] == "",
                "Manual human override")
        record.update(before=before, after=target)
    for record, torso, regional in zip(result, ("white", "valleybrown", "white"),
                                       ("timber", "timber", "brown")):
        require(record["paths"].keys() == result[0]["paths"].keys(), "Shape change")
        for name, path in record["paths"].items():
            require(path.split("/")[2] == (torso if name == "body" else regional),
                    "Unexpected texture for " + name)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, nargs=3)
    inputs = [json.loads(path.read_bytes())["measurements"] for path in parser.parse_args().capture]
    print(json.dumps(contrast(*inputs), indent=2))
