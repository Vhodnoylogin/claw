"""Separate vertical tracking from neck pitch and measure P1 motion in parent space."""
from copy import deepcopy
import json
from math import cos, sin, radians, dist
from statistics import median

import bust_016 as bust

POSES = (("level", 1.65, 0), ("chin-up", 1.65, 25), ("level-again", 1.65, 0),
         ("raised", 1.78, 0), ("standing", 1.65, 0), ("half", 1.28, 0),
         ("low", .88, 0), ("half-return", 1.28, 0), ("standing-return", 1.65, 0),
         ("chin-up-again", 1.65, 25))


def scenario():
    spec = bust.scenario(1.)
    steps = spec["steps"]
    start, stop, tail = [next(i for i, step in enumerate(steps) if step["name"] == key)
                         for key in ("pitch 0 pose", "pitch 60 pose", "active-vanilla-werewolf-timer")]
    rows = []
    for name, h, pitch in POSES:
        seq = deepcopy(steps[start:stop])
        for step in seq:
            step["name"] = step["name"].replace("pitch 0", name)
            if step["name"].endswith(" inventory"):
                nodes = step["args"]["request"]["selection"]["nodes"]
                nodes.extend(f"NPC {side} {bone} P1" for side in "LR" for bone in ("Breast", "PreBreast"))
        frame = seq[0]["args"]["frame"]
        c, s = cos(radians(pitch)), sin(radians(pitch))
        frame["hmd"]["matrix"] = [1, 0, 0, 0, 0, c, -s, h, 0, s, c, 0]
        for hand in ("left", "right"):
            frame[hand]["matrix"][7] = h - .43
        rows.extend(seq)
    steps[start:tail] = rows
    spec["name"] = "CLAW 016 independent pitch and height checks"
    return spec


def local_position(child, parent):
    offset = [(a - b) / parent["scale"] for a, b in zip(child["translation"], parent["translation"], strict=True)]
    return [sum(x * y for x, y in zip(axis, offset, strict=True)) for axis in zip(*parent["rotation"])]


def analyze(folder):
    spec = scenario()
    body = bust.sex_dispatch.analyze_scenario(folder, spec, "female")
    data = {s["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
            for i, s in enumerate(spec["steps"])}
    last, identity = body["frames"][-1], None
    poses, offsets = {}, {"L": [], "R": []}
    for name, _, pitch in POSES:
        frame = next(s["args"]["frame"] for s in spec["steps"] if s["name"] == name + " pose")
        for pos in ("begin", "end"):
            bust.reach_scene.verify_tracking(frame, data[name + " " + pos]["frame"])
        samples = []
        for i in range(3):
            key = f"{name} {i} "
            row = data[key + "inventory"]["result"]
            current = row["actor"], row["lifecycleEpoch"], row["process"]
            bust.require(not row["truncated"] and row["producerFrame"] > last and row["actor"]["form"] == 20
                         and (identity is None or current == identity), "Invalid sample " + key)
            last, identity = row["producerFrame"], current
            geo = row["geometry"]
            measure = bust.headset_pose.geometry_window(data[name + " heading"]["returned"],
                                                        data[key + "before"], geo, data[key + "after"])
            if measure is None:
                continue
            samples.append(measure)
            nodes = {n["name"]: n["world"] for n in geo["nodes"]}
            for side in offsets:
                offsets[side].append(local_position(nodes[f"NPC {side} Breast P1"], nodes[f"NPC {side} PreBreast P1"]))
        bust.require(samples and all(abs(s["worldPitchDegrees"] - pitch) < 3 for s in samples), name)
        poses[name] = {k: median(s[k] for s in samples) for k in samples[0]}
    heights = [poses[name]["cameraHeight"] for name, _, _ in POSES[4:9]]
    return dict(poses=poses, humanRestored=body["humanRestored"],
                crouchTracks=heights[0] > heights[1] > heights[2] < heights[3] < heights[4],
                motionGU={side: max(dist(a, b) for a in rows for b in rows) for side, rows in offsets.items()})
