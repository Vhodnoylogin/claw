"""Read local rotations during symmetric input. This is not a visual curl test."""
from copy import deepcopy
import json
from math import acos, degrees
from statistics import median

import height_016 as h
from qualification_016 import require

HOLDS = (("open", 0), ("grip", 4), ("relax", 0), ("trigger", 1 << 33), ("release", 0))


def scenario():
    spec = h.scenario(True, deep=True)
    steps = spec["steps"]
    names = [s["name"] for s in steps]
    a, b, c = map(names.index, ("level pose", "chin-up pose", "active-vanilla-werewolf-timer"))
    rows = []
    for label, mask in HOLDS:
        seq = deepcopy(steps[a:b])
        for step in seq:
            step["name"] = step["name"].replace("level", label)
            if step["name"].endswith(" inventory"):
                nodes = step["args"]["request"]["selection"]["nodes"]
                nodes[:] = [n for n in nodes if "Finger" in n]
                nodes.extend(f"NPC L Finger{i} [{alias}F{i}]" for alias in "LX"
                             for i in ("10", "11", "12", "30", "31", "32"))
                nodes.extend(("NPC L Hand [LHnd]", "NPC L Hand [RHnd]", "NPC R Hand [RHnd]"))
        for side in ("left", "right"):
            controller = seq[0]["args"]["frame"][side]["controller"]
            controller.update(pressed=mask, touched=mask)
            if label == "trigger":
                controller["axes"][1] = [1., 0.]
        rows.extend(seq)
    steps[a:c] = rows
    return spec


def angle(a, b):
    trace = sum(x*y for r, t in zip(a, b, strict=True) for x, y in zip(r, t, strict=True))
    return degrees(acos(min(1, max(-1, (trace - 1) / 2))))


def analyze(folder):
    spec = scenario()
    require(json.loads((folder / "scenario.json").read_bytes()) == spec, "Wrong scenario")
    data = {s["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
            for i, s in enumerate(spec["steps"])}
    samples = {}
    last = -1
    for label, mask in HOLDS:
        for pos in ("begin", "end"):
            frame = data[f"{label} {pos}"]["frame"]
            for side in ("left", "right"):
                require(frame[side]["controller"]["pressed"] == mask, "Input mismatch")
        samples[label] = []
        for i in range(3):
            r = data[f"{label} {i} inventory"]["result"]
            require(not r["truncated"] and r["actor"]["form"] == 20 and r["producerFrame"] > last,
                    "Invalid actor or stale frame")
            last = r["producerFrame"]
            nodes = r["geometry"]["nodes"]
            rotations = {n["name"]: n["local"]["rotation"] for n in nodes}
            require(len(nodes) == len(rotations) and all(
                f"NPC {side} Finger{i} [RF{i}]" in rotations
                for side in "LR" for i in ("10", "11", "12", "30", "31", "32")), "Incomplete fingers")
            samples[label].append(rotations)
    return {name: {label: median(angle(v[name], base[name]) for v in series for base in samples["open"])
                   for label, series in samples.items()} for name in samples["open"][0]}
