"""Relate fixed CBPC scoring intervals and the NPC grip to observed controller positions."""
from math import dist, isfinite
import json

from qualification_016 import require


def error(frame, rig, units, hand):
    """Driver coordinates are metres, +Y up. The upright headset is the world-space basis."""
    require(frame["hmd"]["matrix"][:3] == [1, 0, 0] and frame["hmd"]["matrix"][4:7] == [0, 1, 0]
            and frame["hmd"]["matrix"][8:11] == [0, 0, 1] and units > 0, "Expected upright HMD")
    x, y, z = [a - b for a, b in zip(frame[hand]["matrix"][3::4], frame["hmd"]["matrix"][3::4], strict=True)]
    expected = [x * units, -z * units, y * units]
    head, wand = rig["uprightHmd"]["world"], rig[hand + "Wand"]["world"]
    displacement = [a - b for a, b in zip(wand["translation"], head["translation"], strict=True)]
    rot = head["rotationRowMajor"]
    local = [sum(a*b for a, b in zip(rot[i::3], displacement, strict=True)) for i in range(3)]
    delta = dist(local, expected)
    require(isfinite(delta) and delta < .01, "Controller disagrees with engine")
    return delta


def verify(folder, spec, mode):
    data = {step["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
            for i, step in enumerate(spec["steps"])}
    count, worst, previous, identity = 0, 0., 0, None
    distances, within = [], []
    for step in spec["steps"]:
        name = step["name"]
        if not name.endswith(" move"):
            continue
        label = name.removesuffix(" move")
        cycle = label[:-1]
        frame = step["args"]["frame"]
        units = data[cycle + "wolf vrScale"]["returned"] * data[cycle + "wolf bodySize"]["returned"]
        if mode == "npc":
            samples = [data[f"{label} {i}"] for i in (7, 8, 9)]
        else:
            contact = data[cycle + "hold " + label[-1]]["result"]
            cb = contact["cbpc"]
            end = cb["windowEndNs"]
            require(not cb["contentionDropsSinceLoad"], "Missing callbacks")
            samples = [data[f"{label} {i}"] for i in range(22)]
            # Include the last pose before the scoring window. The game can deliver
            # only one new World Observer frame during the last second of a hold.
            start = end - 1_000_000_000
            prior = [r for r in samples if r["producerMonotonicNs"] <= start]
            inside = [r for r in samples if start < r["producerMonotonicNs"] <= end]
            require(prior and inside and inside[-1]["refs"][0]["identity"]["runtimeHandle"]
                    == contact["actor"]["runtimeHandle"], "Missing observed pose")
            samples = [prior[-1], *inside]
            within.append(len(inside))
        for row in samples:
            actor, = row["refs"]
            current = row["sessionId"], row["loadGeneration"], actor["identity"]
            require(actor["identity"]["form"] == "0x00000014" and row["producerFrame"] > previous
                    and (identity is None or current == identity) and row["space"] == "world"
                    and row["units"] == "skyrim_engine_units" and row["vrPicking"]["status"] == "available",
                    "Tracking discontinuity")
            identity, previous = current, row["producerFrame"]
            rig = row["vrPicking"]["nodes"]
            for hand in ("left", "right"):
                worst = max(worst, error(frame, rig, units, hand))
            count += 1
        distances.append(round(dist(rig["rightWand"]["world"]["translation"],
                                    rig["uprightHmd"]["world"]["translation"]), 3))
    require(count and len(distances) == {"cbpc": 5, "reactivate": 10, "npc": 9}[mode], "Incomplete movement")
    if mode != "npc":
        near = [d for i, d in enumerate(distances) if i % 5 in (1, 3)]
        far = [d for i, d in enumerate(distances) if i % 5 not in (1, 3)]
        require(max(near) < min(far), "Controls indistinguishable")
    return dict(bothHandsSamples=count, samplesInScoringWindows=within,
                maxWandErrorGU=round(worst, 6), rightWandToHmdGU=distances)
