"""Compare an observed pose with a matching MorphBench NIF/HKX input, one frame at a time."""
from __future__ import annotations

from math import dist, isfinite

import numpy as np

from autotest_geometry import matrix, require, verify_mesh


def check_window(data):
    frame = data["producerFrame"]
    outer, inner = data["geometry"]["window"], data["poseWindow"]
    require(data["geometry"]["sameFrameHavok"] and type(frame) is int and frame > 0
            and outer["startNs"] <= inner["startNs"] < inner["endNs"] <= outer["endNs"],
            "Separate Havok and skin reads")
    for window in (inner, outer):
        require(window["consistent"] and window["traversalComplete"] and window["clock"] == "steady_clock"
                and window["frameBefore"] == frame == window["frameAfter"] and window["frameStable"]
                and window["knockStateStable"] and window["knockStateBefore"] == window["knockStateAfter"]
                == window["knockState"] == inner["knockState"], "Unstable pose")
    return frame


def measured_pass(current, following):
    """The result of a lighting query arrives on the next sample."""
    g = current["geometry"]
    arm = g.get("lighting") or {}
    prior = (following["geometry"].get("lighting") or {}).get("previous") or {}
    if (prior.get("status") != "pass_observed" or not arm.get("armedId")
            or current["actor"] != following["actor"] or current["lifecycleEpoch"] != following["lifecycleEpoch"]):
        return False
    ia, palette = prior.get("ia") or {}, prior.get("palette") or {}
    return bool(prior["id"] == arm["armedId"] and prior["sameFrameAsArm"]
                and prior["frameBefore"] == prior["frameAfter"] == prior["armedFrame"]
                == arm["armedFrame"] == current["producerFrame"] and prior["pipelineActivity"]
                and prior["sameFrameHavok"] and ia.get("vertexMatch") and ia.get("indexMatch")
                and palette.get("status") == "available" and palette.get("cacheFrame") == arm["armedFrame"]
                and prior["paletteMatchesCache"])


def capsule(body, ref, scale):
    """Separate NIF dimensions, the engine rigid frame and the HKX node prediction."""
    shape, world = body["shape"], body["bodyWorld"]
    active = body["membership"] == "cell_world"
    require((active or body["membership"] == "detached") and active == (world is not None)
            and shape["kind"] == "capsule" and shape["status"] == "available"
            and shape["space"] == ("world" if active else "body_local") and body["node"] == ref["bone"]
            and isfinite(scale) and scale > 0, "Invalid body, space or scale")
    local = np.asarray([ref["p1"], ref["p2"]], dtype=float)
    actual = np.asarray([shape["localA"], shape["localB"]] if active else [shape["a"], shape["b"]])
    require(local.shape == actual.shape == (2, 3) and shape["radiusGameUnits"] > 0 and ref["radius"] > 0,
            "Invalid capsule dimensions")
    expected = local * scale
    result = dict(localGU=float(np.linalg.norm(expected - actual, axis=1).max()),
                  radiusGU=abs(ref["radius"] * scale - shape["radiusGameUnits"]))
    if active:
        ends = np.asarray([shape["a"], shape["b"]])
        require(ends.shape == (2, 3), "Invalid world endpoints")
        # Rigid-body lengths are already in game units including actor scale.
        rigid = matrix(dict(world, scale=1.))
        predicted = expected @ rigid[:3, :3].T + rigid[:3, 3]
        # Independent prediction using ONLY the observed bone pose and the file offset.
        pose = matrix(body["nodeWorld"]) @ np.asarray(ref["offset"])
        bound = local @ pose[:3, :3].T + pose[:3, 3]
        result.update(rigidGU=float(np.linalg.norm(predicted - ends, axis=1).max()),
                      nodeGU=float(np.linalg.norm(bound - ends, axis=1).max()),
                      originGU=dist(pose[:3, 3], rigid[:3, 3]))
    require(all(map(isfinite, result.values())), "Invalid capsule measurement")
    return result


def bone_skin(g, ref):
    """Use the exact NIF palette. Never fill absent transforms with a stale matrix."""
    path = verify_mesh(g, ref, allow_sparse=True)
    transforms = [None if row["world"] is None or name not in ref["binds"]
                  else matrix(row["world"]) @ np.asarray(ref["binds"][name])
                  for row, name in zip(g["bones"], ref["bones"], strict=True)]
    errors, cpu, points = [], [], {}
    for vertex, rest, weights in zip(g["vertices"], ref["rest"], ref["weights"], strict=True):
        cpu.append(dist(vertex["cpuPosition"], rest))
        if vertex["predictedWorld"] is None:
            continue
        x = np.append(vertex["cpuPosition"], 1.)
        posed = sum((transforms[int(slot)] @ x)[:3] * w for slot, w in weights.items()) / sum(weights.values())
        errors.append(dist(posed, vertex["predictedWorld"]))
        points[vertex["index"]] = posed
    require(points and all(map(isfinite, cpu + errors)), "No comparable surface")
    return dict(path=path, missing=g["missingBoneNodes"], total=len(cpu), resolved=len(errors),
                cpuGU=max(cpu), skinGU=max(errors)), points


def with_morphs(bench, ref, values):
    """Apply independently measured inputs in MorphBench before any skinning."""
    name, ids = ref["name"], ref["indices"]
    channels = {n for n in bench.morphs() if bench.morph_deltas(name, n) is not None}
    require(channels and values.keys() == channels and all(map(isfinite, values.values())),
            "Incomplete or non-finite TRI inputs")
    shape = bench.model.shape(name)
    require(shape.vertex_count == ref["vertices"] and np.array_equal(shape.verts[ids], ref["rest"]),
            "Different NIF input")
    previous = bench.sliders()
    try:
        bench.set_sliders(values, replace=True)
        return dict(ref, rest=bench.deformed(name)[ids].tolist())
    finally:
        bench.set_sliders(previous, replace=True)


def envelope_gaps(points, ends, radii):
    """Signed distances from selected skin points to the nearest capsule surface."""
    starts, vectors = ends[:, 0], ends[:, 1] - ends[:, 0]
    d = np.asarray(points)[:, None] - starts
    squares = (vectors * vectors).sum(axis=1)
    project = (vectors * d).sum(axis=2)
    t = np.divide(project, squares, out=np.zeros_like(project), where=squares > 0).clip(0., 1.)
    distances = np.linalg.norm(d - t[:, :, None] * vectors, axis=2) - radii
    return distances.min(axis=1)


def compare(data, ref, actor_scale):
    frame = check_window(data)
    g = data["geometry"]
    require(data["bodyStatus"] == "available" and data["truncated"] is False
            and g["perspective"] == "third-person" and abs(g["rootWorld"]["scale"] - actor_scale) < 1e-5,
            "Incomplete capture or inconsistent actor scale")
    mesh, points = bone_skin(g, ref)
    capsules = {row["bone"]: row for row in ref["capsules"]}
    bodies = {b["node"]: b for b in data["bodies"]}
    require(capsules and len(capsules) == len(ref["capsules"]) == len(data["bodies"])
            and bodies.keys() == capsules.keys(),
            "Ambiguous or different body inventory")
    errors = {name: capsule(body, capsules[name], actor_scale) for name, body in bodies.items()}
    active = [name for name, body in bodies.items() if body["membership"] == "cell_world"]
    report = dict(frame=frame, knock=data["poseWindow"]["knockState"], active=len(active),
                  mesh=mesh, errors=errors)
    if len(active) == len(bodies):
        ends, predicted, radii = [], [], []
        for name in active:
            body, source = bodies[name], capsules[name]
            shape = body["shape"]
            pose = matrix(body["nodeWorld"]) @ np.asarray(source["offset"])
            ends.append([shape["a"], shape["b"]])
            predicted.append(np.asarray([source["p1"], source["p2"]]) @ pose[:3, :3].T + pose[:3, 3])
            radii.append(shape["radiusGameUnits"])
        surface = list(points.values())
        live = envelope_gaps(surface, np.asarray(ends), radii)
        editor = envelope_gaps(surface, np.asarray(predicted), radii)
        report["skin"] = dict(samples=len(live), engineMedianGU=float(np.median(live)),
                              poseMedianGU=float(np.median(editor)),
                              maxDifferenceGU=float(np.max(np.abs(live - editor))))
    return report
