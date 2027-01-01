"""Separate vertical tracking from neck pitch and measure P1 motion in parent space."""
from copy import deepcopy
import json
from math import atan2, degrees, cos, sin, radians, dist
from statistics import median

import bust_016 as bust

POSES = (("level", 1.65, 0), ("chin-up", 1.65, 25), ("level-again", 1.65, 0),
         ("raised", 1.78, 0), ("standing", 1.65, 0), ("half", 1.28, 0),
         ("low", .88, 0), ("half-return", 1.28, 0), ("standing-return", 1.65, 0),
         ("chin-up-again", 1.65, 25))


CONTROL = (("chin-down", 1.65, -25),)


DEEP = (("deep", 1.65, -72), ("down-low", .88, -72), ("down-return", 1.65, -72))
LOWER = {"pelvis": "NPC Pelvis [Pelv]", "leftFoot": "NPC L Foot [Lft ]", "rightFoot": "NPC R Foot [Rft ]"}


def scenario(control=False, with_holds=False, deep=False):
    spec = bust.scenario(1.)
    steps = spec["steps"]
    start, stop, tail = [next(i for i, step in enumerate(steps) if step["name"] == key)
                         for key in ("pitch 0 pose", "pitch 60 pose", "active-vanilla-werewolf-timer")]
    rows = []
    for name, h, pitch in POSES + (CONTROL if control else ()) + (DEEP if deep else ()):
        seq = deepcopy(steps[start:stop])
        for step in seq:
            step["name"] = step["name"].replace("pitch 0", name)
            if step["name"].endswith(" inventory"):
                nodes = step["args"]["request"]["selection"]["nodes"]
                nodes.extend(f"NPC {side} {bone} P1" for side in "LR" for bone in ("Breast", "PreBreast"))
                if deep:
                    nodes.extend(LOWER.values())
                    nodes.extend(f"NPC {side} Finger{i} [RF{i}]" for side in "LR"
                                 for i in ("10", "11", "12", "30", "31", "32"))
        frame = seq[0]["args"]["frame"]
        c, s = cos(radians(pitch)), sin(radians(pitch))
        frame["hmd"]["matrix"] = [1, 0, 0, 0, 0, c, -s, h, 0, s, c, 0]
        for hand in ("left", "right"):
            frame[hand]["matrix"][7] = h - .43
        rows.extend(seq)
        if control:
            query = deepcopy(next(s for s in steps if s["name"] == "wolf 0.3575 status"))
            query["name"] = name + " contacts"
            query["args"].update(script="CLAWPhysicsControl", args=[0])
            rows.append(query)
    if with_holds:
        bust.require(control, "Combined controls require both pitch directions")
        contact = contact_scenario()["steps"]
        begin = next(i for i, step in enumerate(contact) if step["name"] == "wolf vrScale")
        end = next(i for i, step in enumerate(contact) if step["name"] == "active-vanilla-werewolf-timer")
        # Record scale and sample the female chest lower than the male neck-adjacent probe.
        rows.extend(step for step in contact[:begin] if step["name"] == "wolf bodySize")
        for step in contact[begin:end]:
            if step["name"] in ("1 move", "3 move"):
                matrix = step["args"]["frame"]["right"]["matrix"]
                matrix[3], matrix[7], matrix[11] = .14, 1.225, .02
            rows.append(step)
    steps[start:tail] = rows
    spec["name"] = "CLAW 016 independent pitch and height checks"
    return spec


def local_position(child, parent):
    offset = [(a - b) / parent["scale"] for a, b in zip(child["translation"], parent["translation"], strict=True)]
    return [sum(x * y for x, y in zip(axis, offset, strict=True)) for axis in zip(*parent["rotation"])]


def analyze(folder, control=False, with_holds=False, deep=False):
    spec = scenario(control, with_holds, deep)
    body = bust.sex_dispatch.analyze_scenario(folder, spec, "female")
    data = {s["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
            for i, s in enumerate(spec["steps"])}
    bust.require(data["family"]["returned"] == "CLAW.CBBE.2.0.3.Geometry1" and
                 all(data[k]["returned"] == 1 for k in ("human source", "wolf source", "wolf output", "wolf readback"))
                 and data["human output"]["returned"] == 0, "Maximum CBBE morph or human reset missing")
    last, identity = body["frames"][-1], None
    for shape in bust.POINTS:
        stream = data["stream " + shape]["result"]
        bust.require(stream["producerFrame"] > last and stream["actor"]["form"] == 20, "Stale mesh")
        last = stream["producerFrame"]
        bust.stream(stream["geometry"], shape)
    poses, offsets = {}, {"L": [], "R": []}
    for name, _, pitch in POSES + (CONTROL if control else ()) + (DEEP if deep else ()):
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
            if deep:
                before, after = ([data[key + pos]["cam" + a] for a in "XYZ"] for pos in ("before", "after"))
                for label, bone in LOWER.items():
                    measure.update(bust.headset_pose.offset(label, before, nodes[bone]["translation"], after,
                                                            radians(data[name + " heading"]["returned"])))
            for side in offsets:
                offsets[side].append(local_position(nodes[f"NPC {side} Breast P1"], nodes[f"NPC {side} PreBreast P1"]))
        # DevBench reports Euler rotation about the world X axis. Tracking is actor-relative.
        heading = radians(data[name + " heading"]["returned"])
        angle = radians(pitch)
        expected = degrees(atan2(cos(heading) * sin(angle), cos(angle)))
        bust.require(samples and all(abs(s["worldPitchDegrees"] - expected) < 3 for s in samples), name)
        poses[name] = {k: median(s[k] for s in samples) for k in samples[0]}
    heights = [poses[name]["cameraHeight"] for name, _, _ in POSES[4:9]]
    statuses = [data[name + " contacts"]["returned"] for name in poses] if control else []
    if deep and control:
        bust.require(all(value > 0 for value in statuses), "Contact provider inactive during pose sweep")
        bust.require(abs(data["wolf 0.3605 rig"]["returned"] - 1.1) < .001,
                     "Wolf view calibration did not engage")
    return dict(poses=poses, contactStatuses=statuses, humanRestored=body["humanRestored"],
                crouchTracks=heights[0] > heights[1] > heights[2] < heights[3] < heights[4],
                motionGU={side: max(dist(a, b) for a in rows for b in rows) for side, rows in offsets.items()})


def rigid_neck(mesh, tri, folder, control=False, with_holds=False):
    """PyNifly Body_1.nif and dict(trip_records(Body.tri)[1]). No stereo visibility inference."""
    import numpy as np

    neck = "NPC Neck [Neck]"
    points = []
    for shape in mesh.shapes:
        if shape.flags & 1:
            continue
        ids = [i for i, weight in shape.bone_weights.get(neck, []) if weight >= .99999]
        if not ids:
            continue
        bind = shape.get_shape_skin_to_bone(neck)
        vertices = np.array(shape.verts, dtype=float)
        for key, factor, rows in tri.get(shape.name, []):
            if key == "CLAWTorsoBreastSize":
                for i, *delta in rows:
                    vertices[i] += np.array(delta) * factor
        points.extend(vertices[ids] @ np.array(bind.rotation).T * bind.scale + np.array(bind.translation))
    bust.require(len(points) == 805, "Different neck weights")
    steps = scenario(control, with_holds)["steps"]
    data = {s["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes()) for i, s in enumerate(steps)}
    result = {}
    for name, _, pitch in POSES + (CONTROL if control else ()):
        heading = data[name + " heading"]["returned"]
        yaw, tilt = radians(heading), radians(pitch)
        forward = np.array([sin(yaw) * cos(tilt), cos(yaw) * cos(tilt), sin(tilt)])
        rows = []
        for i in range(3):
            prefix = f"{name} {i} "
            geo = data[prefix + "inventory"]["result"]["geometry"]
            before, after = data[prefix + "before"], data[prefix + "after"]
            if not bust.headset_pose.geometry_window(heading, before, geo, after):
                continue
            camera = np.mean([[c["cam" + axis] for axis in "XYZ"] for c in (before, after)], axis=0)
            node, = [n["world"] for n in geo["nodes"] if n["name"] == neck]
            delta = np.asarray(points) @ np.array(node["rotation"]).T * node["scale"] + node["translation"] - camera
            rows.append((float(np.linalg.norm(delta, axis=1).min()), float((delta @ forward).max())))
        result[name] = dict(samples=len(rows), nearestGU=min(r[0] for r in rows),
                            estimatedMaxDepthGU=max(r[1] for r in rows))
    return result


def contact_scenario():
    """Reuse the male hand path to compare the same probe with maximum CBBE."""
    from interaction_scene import scenario as interaction

    spec = interaction("cbpc", "1.1.3")
    reference = scenario(True)["steps"]
    steps = spec["steps"]
    first = next(i for i, step in enumerate(steps) if step["name"] == "humanidle pose")
    last = next(i for i, step in enumerate(steps) if step["name"] == "guard1")
    start = next(i for i, step in enumerate(reference) if step["name"] == "change disposable human")
    stop = next(i for i, step in enumerate(reference) if step["name"] == "guard1")
    steps[first:last] = reference[start:stop]
    query = next(step for step in reference if step["name"] == "level contacts")
    for i in reversed(range(len(steps))):
        if steps[i]["name"].startswith("hold "):
            steps.insert(i + 1, dict(deepcopy(query), name=steps[i]["name"] + " status"))
    return spec


def chest_control():
    spec = contact_scenario()
    steps = spec["steps"]
    arm = next(s for s in steps if s["name"] == "arm")
    for i in reversed(range(len(steps))):
        name = steps[i]["name"]
        if name in ("1 move", "3 move"):
            matrix = steps[i]["args"]["frame"]["right"]["matrix"]
            matrix[3], matrix[7], matrix[11] = .205, 1.19, .105
        if name in {f"{j} {k}" for j in range(5) for k in (6, 12)}:
            steps.insert(i + 1, dict(deepcopy(arm), name="checkpoint " + name))
    return spec


def contact_report(folder, with_height=False, checkpoints=False):
    import controller_check_016
    from interaction_report import verify_tracking
    from probe_windows import held_batches

    spec = scenario(True, True) if with_height else contact_scenario()
    if checkpoints:
        spec = chest_control()
    state = json.loads((folder / "state.json").read_bytes())
    bust.require(json.loads((folder / "scenario.json").read_bytes()) == spec and
                 state["result"] == "passed" and state["restored"] and not state["restoreErrors"] and
                 state["saveCustody"]["status"] == "unchanged" and state["gameTermination"]["kind"] == "normal_close"
                 and state["gameTermination"]["exitCode"] == 0, "Incomplete contact test")
    values = {step["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
              for i, step in enumerate(spec["steps"])}
    bust.require(values["player sex"]["actor"]["sex"] == "female" and values["human source"]["returned"] == 1,
                 "Wrong character or input")
    samples = []
    for step in spec["steps"]:
        name, args = step["name"], step["args"]
        if name.endswith(" move"):
            verify_tracking(args["frame"], values["tracked " + name.split()[0]]["frame"])
        if args.get("extension") == "autotest.cbpc":
            samples.append((name, args["request"], values[name]["result"]))
    labels = [f"hold {i}" for i in range(5)]
    hits = []
    for label, _, events in held_batches(samples, labels, 1_000_000_000,
                                         checkpoints=[k for k in values if k.startswith("checkpoint ")]):
        hits.append(dict(label=label, chest=sum(e["stringArg"] == "CLAWContactChestReceiver" for e in events),
                         events=sorted(set(e["name"] for e in events)), nodes=sorted(set(e["stringArg"] for e in events)),
                         status=values[label + " status"]["returned"]))
    bust.require([row["label"] for row in hits] == labels, "Missing hold")
    return dict(run=folder.name, steps=len(spec["steps"]), holds=hits,
                windowSequences=[sample["cbpc"]["sequence"] for _, _, sample in samples],
                tracking=controller_check_016.verify(folder, spec, "cbpc"))
