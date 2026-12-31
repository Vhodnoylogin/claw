"""CBBE control and maximum input under a tracked virtual headset, without screenshots."""
from copy import deepcopy
from hashlib import sha256
import json
from math import cos, dist, isfinite, radians, sin
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3] / "claw vr/test/components/vr-body"))
from compatibility_016 import papyrus
from qualification_016 import require
import headset_pose
import reach_scene
import sex_dispatch

PLAYER = {"form": "0x00000014"}
SOURCE = [PLAYER, "Breasts", "CLAW.AdapterTest"]
TARGET = "CLAWTorsoBreastSize"
CLAW = "CLAWDistributionNative"
POINTS = {"body_CLAWChest": [0, 250, 977, 2165], "ChestBlend": [0, 75, 780, 1409],
          "fur_chest": [0, 46, 292, 491]}
POSES = (0, 60, 75)
TOPOLOGY = {"body_CLAWChest": (2166, "dafc02942171b111"), "ChestBlend": (1410, "1a25a5b03e318430"),
            "fur_chest": (492, "09112f15aa2a53fd")}
TRI_PATH = "meshes/actors/werewolfbeast/claw/firstperson/female/body.tri"


def scenario(size=1.0):
    require(size in (0.0, 1.0), "Expected a paired input")
    spec = sex_dispatch.scenario("rc2", "female")
    spec["name"] = f"CLAW VR CBBE input {size:.1f}"
    rows = spec["steps"]
    at = next(i for i, row in enumerate(rows) if row["name"] == "guard1")
    rows[at:at] = [
        papyrus("input", "NiOverride", "SetBodyMorph", SOURCE + [size]),
        papyrus("human source", "NiOverride", "GetBodyMorph", SOURCE, checks={"returned": size}),
    ]
    at = next(i for i, row in enumerate(rows) if row["name"] == "active-vanilla-werewolf-timer")
    steps = [
        papyrus("family", CLAW, "GetMorphFamily", [PLAYER]),
        papyrus("wolf source", "NiOverride", "GetBodyMorph", SOURCE),
        papyrus("wolf output", CLAW, "GetOwnMorph", [PLAYER, TARGET]),
        papyrus("wolf readback", "NiOverride", "GetBodyMorph", [PLAYER, TARGET, "CLAW.Distribution"]),
    ]
    inventory = next(row for row in rows if row["name"].endswith(" inventory"))
    for shape, points in POINTS.items():
        item = deepcopy(inventory)
        item["name"] = "stream " + shape
        item["args"]["request"]["selection"] = dict(name=shape, topology=True, indices=points)
        item["assert"] = [{"path": k, "equals": v} for k, v in (
            ("result.actor.form", 20), ("result.truncated", False), ("result.geometry.status", "available"),
            ("result.geometry.window.consistent", True), ("result.geometry.vertexStatus", "available"),
            ("result.geometry.vertexSamples", len(points)))]
        steps.append(item)
    for pitch in POSES:
        tag = f"pitch {pitch}"
        seq = list(reach_scene.pose(tag, 1.65, 1.22))
        frame = seq[0]["args"]["frame"]
        a = radians(pitch)
        frame["hmd"]["matrix"] = [1, 0, 0, 0, 0, cos(a), sin(a), 1.65, 0, -sin(a), cos(a), 0]
        for hand in ("left", "right"):
            frame[hand]["matrix"][11] = -.58
        steps.extend(seq[:10])
        steps.append(papyrus(tag + " heading", "ObjectReference", "GetAngleZ", [], PLAYER["form"]))
        for n in range(3):
            prefix = f"{tag} {n} "
            def camera(label):
                return dict(name=prefix + label, tool="camera", args={"action": "get"},
                            observe=True, timeout=8, **{"assert": []})
            item = deepcopy(inventory)
            item["name"] = prefix + "inventory"
            item["args"]["request"]["selection"] = {"nodes": list(headset_pose.BONES.values())}
            steps.extend((camera("before"), item, camera("after")))
        steps.append(seq[-1])
    rows[at:at] = steps
    rows.append(papyrus("human output", "NiOverride", "GetBodyMorph", [PLAYER, TARGET, "CLAW.Distribution"]))
    return spec


def stream(geometry, name):
    """Original skin-partition coordinates. Do not compare posed world-space vertices."""
    match, = geometry["matches"]
    count, topo = TOPOLOGY[name]
    require(geometry["status"] == geometry["vertexStatus"] == "available"
            and geometry["perspective"] == "third-person"
            and geometry["window"]["consistent"] and geometry["window"]["traversalComplete"]
            and geometry["stream"]["source"] == "skinPartition.buffData.rawVertexData"
            and geometry["stream"]["indexSpace"] == "runtime_global"
            and match["name"] == name and match["vertexCount"] == count and not match["appCulled"]
            and geometry["topology"]["directFNV64"] == geometry["topology"]["mappedFNV64"] == topo,
            "Unexpected vertex source for " + name)
    rows = geometry["vertices"]
    require([r["index"] for r in rows] == POINTS[name] and all(
        len(r["cpuPosition"]) == 3 and all(map(isfinite, r["cpuPosition"])) for r in rows),
        "Missing or invalid positions for " + name)
    return [r["cpuPosition"] for r in rows]


def analyze(folder, size):
    spec = scenario(size)
    body = sex_dispatch.analyze_scenario(folder, spec, "female")
    values = {s["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
              for i, s in enumerate(spec["steps"])}
    identity, last = None, body["frames"][-1]

    def sample(label):
        nonlocal identity, last
        row = values[label]["result"]
        current = row["actor"], row["lifecycleEpoch"], row["process"]
        require(row["actor"]["form"] == 20 and not row["truncated"] and row["producerFrame"] > last
                and (identity is None or current == identity), "Player or frame drift")
        identity, last = current, row["producerFrame"]
        return row["geometry"]

    require(values["family"]["returned"] == "CLAW.CBBE.2.0.3.Geometry1", "Different source family")
    readings = {k: values[k]["returned"] for k in ("human source", "wolf source", "wolf output",
                                                   "wolf readback", "human output")}
    require(all(readings[k] == size for k in ("human source", "wolf source", "wolf output", "wolf readback"))
            and readings["human output"] == 0, "CBBE or wolf morph mismatch")
    vertices = {key: stream(sample("stream " + key), key) for key in POINTS}
    steps = {r["name"]: r for r in spec["steps"]}
    poses = {}
    subject, prev = None, 0
    for pitch in POSES:
        tag = f"pitch {pitch}"
        for pos in ("begin", "end"):
            reach_scene.verify_tracking(steps[tag + " pose"]["args"]["frame"], values[tag + " " + pos]["frame"])
        height = []
        for i in range(8):
            row = values[f"{tag} sample {i}"]
            current = row["sessionId"], row["loadGeneration"], row["refs"][0]["identity"]
            require(row["producerFrame"] > prev and (subject is None or current == subject), "Stale controller")
            subject, prev = current, row["producerFrame"]
            height.append(reach_scene.heights(row, True))
        heading = values[tag + " heading"]["returned"]
        frames, rejected, measures = [], [], []
        for n in range(3):
            prefix = f"{tag} {n} "
            geometry = sample(prefix + "inventory")
            result = headset_pose.geometry_window(heading, values[prefix + "before"], geometry, values[prefix + "after"])
            if result is None:
                rejected.append(last)
            else:
                frames.append(last)
                measures.append(result)
        require(measures and all(abs(m["worldPitchDegrees"] + pitch) < 3 for m in measures),
                "No stable camera readings at requested pitch " + tag)
        poses[str(pitch)] = dict(frames=frames, rejected=rejected,
                                 medians={k: round(median(r[k] for r in measures), 3) for k in measures[0]},
                                 height={k: round(median(r[k] for r in height[-4:]), 3)
                                         for k in ("leftWand", "rightWand", "left", "right")})
    return dict(morph=readings, positions=vertices, poses=poses, humanRestored=body["humanRestored"],
                beastScale=body["beastScale"], shapes=len(body["shapes"]))


def compare(a, b, tri, expected):
    """Validate in-game changes against the original, matching installed player TRI."""
    sys.path.insert(0, str(HERE.parents[2] / "src/python/build-tools"))
    from surface_edits import trip_records
    raw = tri.read_bytes()
    require(sha256(raw).hexdigest() == expected, "Unverified VR TRI")
    require(a["morph"]["wolf readback"] == 0 and b["morph"]["wolf readback"] == 1, "Wrong comparison")
    return compare_points(a["positions"], b["positions"], trip_records(raw)[1], expected)


def compare_points(control, large, records, expected):
    errors, movement = [], []
    for k, ids in POINTS.items():
        targets, = [columns for name, columns in records if name == k]
        (gain, rows), = [(factor, rows) for key, factor, rows in targets if key == TARGET]
        targets = {i: [v * gain for v in xyz] for i, *xyz in rows if i in ids}
        for i, p, q in zip(ids, control[k], large[k], strict=True):
            delta = [y - x for x, y in zip(p, q, strict=True)]
            error = dist(targets[i], delta)
            require(isfinite(error), "Invalid displacement")
            errors.append(error)
            movement.append(dist(p, q))
    require(max(errors) < .0001 and max(movement) > 5, "Vertex deltas disagree with player TRI")
    return dict(triSha256=expected, samples=len(errors), maxErrorGU=round(max(errors), 8),
                maxDisplacementGU=round(max(movement), 5))
