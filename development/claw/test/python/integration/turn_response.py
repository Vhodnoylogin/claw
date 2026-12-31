"""Summarize sampled FSMP body motion relative to each moving parent, in GU."""
from copy import deepcopy
import json
import math
from pathlib import Path
from statistics import median

PAIRS = {"upper": (0, 2), "lower": (1, 3), "left": (4, 6), "right": (5, 7)}
# Female 3BA fixture at unit scale. The two secondary links have no XY spring.
TUNING_016 = {(0, 2): (.85, 15, 17), (1, 3): (.8, 13, 15),
              (4, 6): (.9, 18, 20), (5, 7): (.9, 18, 20),
              (1, 2): (.65, 0, 0), (2, 3): (.65, 0, 0)}
NODES = ("NPC Spine [Spn0]", "NPC Pelvis [Pelv]", "CLAW Belly Motion",
         "CLAW Belly Lower Motion", "NPC L PreBreast P1", "NPC R PreBreast P1",
         "NPC L Breast P1", "NPC R Breast P1")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def local(parent, child):
    offset = [b-a for a, b in zip(parent["translation"], child["translation"], strict=True)]
    axes = list(zip(*parent["rotation"], strict=True))
    require(len(axes) == len(offset) == 3, "Invalid transform")
    return [sum(a*b for a, b in zip(axis, offset, strict=True)) for axis in axes]


def sample(result, xy, *, male=False):
    f = result["fsmp"]
    require(result["actor"]["form"] == 20 and f["status"] == "observed" and f["ready"]
            and not f["truncated"] and not f["droppedCallbacks"] and not f["diagnostic"]
            and f["post"]["renderFrame"] == result["producerFrame"], "Incomplete FSMP sample")
    bodies = sorted(f["bodies"], key=lambda b: b["bodyIndex"])
    nodes = (NODES[0], NODES[2]) if male else NODES
    pairs = {"belly": (0, 1)} if male else PAIRS
    for i, (b, name) in enumerate(zip(bodies, nodes, strict=True)):
        require(b["bodyIndex"] == i and b["node"].split("Armor_00000000 ")[-1] == name
                and b["perspective"] == "third-person" and b["actor"] == 20
                and b["runtimeHandle"] == result["actor"]["runtimeHandle"], "Wrong body")
    links = f["constraints"]
    wanted = set(pairs.values()) | (set() if male else {(1, 2), (2, 3)})
    require(len(links) == len(wanted) and {(c["a"]["bodyIndex"], c["b"]["bodyIndex"]) for c in links}
            == wanted, "Different links")
    for c in links:
        target = xy
        if male:
            # The male fixture is scaled. Read the scale from the travel limit,
            # then independently check mass and all three spring coefficients.
            target = .9
            scale = c["upper"][0] / .65
            require(xy == "0.16.0" and .5 < scale < 2
                    and math.isclose(bodies[1]["mass"], .16 * scale**3, rel_tol=1e-5)
                    and all(math.isclose(a, k * scale**3, rel_tol=1e-5) for a, k in zip(
                        c["stiffness"][:3], (20, 24, 2), strict=True)), "Unexpected male spring")
        elif xy == "0.16.0":
            target, kx, ky = TUNING_016[c["a"]["bodyIndex"], c["b"]["bodyIndex"]]
            require(all(abs(a-b) < 1e-5 for a, b in zip(c["stiffness"][:2], [kx, ky], strict=True)),
                    "Unexpected horizontal stiffness")
        require(c["enabled"] and all(abs(x-y) < 1e-6 for x, y in zip(
            c["damping"][:3], [target, target, .8], strict=True)), "Unexpected tuning")
    pos = {key: local(bodies[a]["post"], bodies[b]["post"]) for key, (a,b) in pairs.items()}
    require(all(math.isfinite(v) for row in pos.values() for v in row), "Invalid position")
    return f["post"]["observedNs"], pos


def scenario():
    data = Path(__file__).resolve().parents[2] / "resources/autotest/se-motion.json"
    spec = json.loads(data.read_bytes())
    steps = spec.pop("setup")
    sample_step, turn = spec.pop("sample"), spec.pop("turn")
    steps.extend(dict(sample_step, name=f"held {i}") for i in range(10))
    for j, yaw in enumerate(spec.pop("yaw")):
        action = deepcopy(turn)
        action["name"] = f"turn {j}"
        action["args"]["args"][2] = float(yaw)
        steps.append(action)
        steps.extend(dict(sample_step, name=f"after turn {j} sample {i}") for i in range(10))
    steps.extend(spec.pop("cleanup"))
    return dict(spec, steps=steps)


def spine_rotation(before, after, requested):
    """Compare the horizontal axes of the observed parent transforms.

    Skyrim uses clockwise headings. The animated spine has its own motion.
    Reject a stationary spine, the opposite direction and a double turn by
    requiring the measured change to be closer to the target than either
    zero or twice the requested change.
    """
    def dot(a, b):
        return sum(x * y for x, y in zip(a, b, strict=True))
    measured = math.degrees(math.atan2(dot(after[0], before[1]), dot(after[0], before[0])))
    require(abs(measured - requested) < abs(requested) / 2, "Spine did not follow the requested turn")
    return round(measured, 3)


def summarize(folder, xy, *, male=False):
    state = json.loads((folder / "state.json").read_bytes())
    require(state["result"] == "passed" and state["restored"] and not state["restoreErrors"]
            and state["saveCustody"]["status"] == "unchanged" and state["gameTermination"]["exitCode"] == 0
            and state["gameTermination"]["kind"] == "normal_close", "Unqualified game run")
    if male:
        from coat_check_016 import scenario as coat_scenario
        spec = coat_scenario("se", male=True)
    else:
        spec = scenario()
    require(json.loads((folder / "scenario.json").read_bytes()) == spec, "Different scenario")
    steps = {r["name"]: i for i, r in enumerate(spec["steps"])}

    def get(i):
        return json.loads((folder / f"step-{i:03}.json").read_bytes())["result"]
    groups = []
    identity = None
    previous = 0
    if xy == "0.16.0":
        def spine(i):
            return next(b["post"]["rotation"] for b in get(i)["fsmp"]["bodies"] if b["bodyIndex"] == 0)
        start = spine(steps["held 9"])
        i = steps["observe-current-himbo-wolf" if male else "observe-current-3ba-wolf"]
        initial, = json.loads((folder / f"step-{i:03}.json").read_bytes())["refs"]
        require(initial["actor"]["race"] == "0x000CDD84" and initial["identity"]["form"] == "0x00000014",
                "Wrong initial actor")
        yaw = math.degrees(initial["anglesRadians"][2])
    for turn in range(4):
        rows = []
        for index in range(10):
            r = get(steps[f"after turn {turn} sample {index}"])
            current = (r["process"], r["lifecycleEpoch"], r["actor"])
            identity = identity or current
            require(identity == current, "Actor or session changed")
            stamp, pos = sample(r, xy, male=male)
            require(stamp > previous, "Reused sample")
            previous = stamp
            rows.append((stamp, pos))
        times = [(t-rows[0][0])/1e9 for t,_ in rows]
        group = {"spanSeconds": round(times[-1], 3)}
        if xy == "0.16.0":
            target = spec["steps"][steps[f"turn {turn}"]]["args"]["args"][2]
            end = spine(steps[f"after turn {turn} sample 9"])
            delta = math.remainder(target - yaw, 360.)
            group.update(requestedDelta=round(delta, 3), observedSpineDelta=spine_rotation(start, end, delta))
            start, yaw = end, target
        for key in rows[0][1]:
            points = [p[key] for _,p in rows]
            distance = sum(math.dist(a[:2], b[:2]) for a,b in zip(points,points[1:]))
            group[key] = dict(horizontalPathPerSecond=round(distance/times[-1], 5),
                              medianLocalZ=round(median(p[2] for p in points), 5))
        groups.append(group)
    return dict(run=folder.name, dampingXY=xy, turns=groups)


if __name__ == "__main__":
    import sys
    result = scenario() if sys.argv[1:] == ["--scenario"] else summarize(
        Path(sys.argv[1]), "0.16.0" if sys.argv[2] == "0.16.0" else float(sys.argv[2]))
    print(json.dumps(result, indent=2))
