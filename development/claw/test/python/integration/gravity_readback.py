"""Measure CLAW SE surface sag in a completed Autotest run, relative to each live parent."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

import numpy as np

from autotest_geometry import matrix, read, require, samples, verify_mesh
from gravity_evidence import compare_motion, compare_static, compare_zero, evidence, inactive_error


def preview_inputs(run, steps):
    """Record only the selected fixture key and traits that were actually available."""
    def result(index):
        return read(run / f"step-{index:03d}.json")

    available, values = {}, {}
    inputs = {"humanValues": {}, "humanValueProvenance": {}, "availability": available,
              "sourceMode": "CLAW SE " + run.name + " / controlled input key only"}
    for i, step in enumerate(steps):
        if step["name"] == "CLAW effective before":
            inputs["actorWeight"] = result(i)["refs"][0]["actor"]["weight"]["normalizedNPCWeight"]
        args = step.get("args", {})
        method = args.get("function")
        if method not in ("GetBodyMorph", "GetMorphFamily", "HasHumanTrait", "GetHumanTrait"):
            continue
        parameters = args["args"]
        if parameters[0] != {"form": "0x00000014"}:
            continue
        packet = result(i)
        require(packet["called"], "Unobserved preview input")
        value = packet["returned"]
        if method == "GetMorphFamily":
            inputs["profileId"] = value
        elif method == "GetBodyMorph":
            if parameters[2] == "CLAW.AdapterTest":
                inputs["humanValues"][parameters[1]] = value
                inputs["humanValueProvenance"][parameters[1]] = "GetBodyMorph / CLAW.AdapterTest"
        else:
            (available if method == "HasHumanTrait" else values)[parameters[1]] = value
    require(available.keys() == values.keys() and all(type(x) is bool for x in available.values()),
            "Missing trait availability")
    inputs["humanTraits"] = {name: values[name] for name, present in available.items() if present}
    return inputs


def morph_values(packet, sex, requested):
    actor, = packet["refs"]
    snapshot, = packet["skee"]
    require(actor["identity"]["form"] == "0x00000014" and actor["actor"]["race"] == "0x000CDD84"
            and actor["identity"]["runtimeHandle"] and actor["rootIdentity"]["firstPerson"] is False
            and actor["actor"]["sex"] == int(sex == "female") and actor["loaded3D"]
            and actor["identity"] == snapshot["identity"] and actor["rootIdentity"] == snapshot["rootIdentity"]
            and snapshot["status"] == snapshot["provider"]["status"] == "available", "Wrong actor or SKEE source")
    result = {}
    for row in snapshot["morphs"]:
        name, field = row["name"], row["aggregate"]
        require(name not in result and row["status"] == field["status"] == "available"
                and field["method"] == "GetBodyMorphs" and np.isfinite(field["value"]), "Invalid SKEE channel")
        result[name] = field["value"]
    require(result.keys() == set(requested), "Wrong SKEE inputs")
    return actor["rootIdentity"], result, actor["identity"]


def measure(g, ref, drivers, values, *, allow_sparse=False):
    """Compare the sampled palette with the same pose after resetting only the named drivers."""
    path = verify_mesh(g, ref, allow_sparse=allow_sparse)
    points = np.asarray([v["cpuPosition"] for v in g["vertices"]])
    expected = np.array(ref["rest"], dtype=float)
    for name, displacement in ref["deltas"].items():
        expected += values[name] * np.asarray(displacement)
    error = float(np.abs(points - expected).max())
    require(error < 0.001, f"{ref['name']}: CPU stream differs from NIF + effective TRI by {error:g}")
    # A sparse actor may have no NiNode for a palette slot. Never discard a
    # weight or substitute an earlier cached pose for that vertex.
    resolved = np.array([v["predictedWorld"] is not None for v in g["vertices"]])
    ids = np.array(ref["indices"])[resolved]
    result_info = {"path": path, "cpuError": error, "worldError": None, "drivers": {},
                   "unresolvedVertices": np.array(ref["indices"])[~resolved].tolist(),
                   "unresolvedSlots": g["missingBoneNodes"]}
    if not resolved.any():
        return result_info
    points = points[resolved]
    homogeneous = np.column_stack((points, np.ones(len(points))))
    result = np.zeros_like(points, dtype=float)
    weights = np.zeros((len(points), len(ref["bones"])))
    for i, channels in enumerate(row for row, keep in zip(ref["weights"], resolved, strict=True) if keep):
        for slot, amount in channels.items():
            weights[i, int(slot)] = amount
    weights /= weights.sum(axis=1, keepdims=True)
    offsets, delta = {}, np.zeros_like(result)
    for index, name in enumerate(ref["bones"]):
        factor = weights[:, index, None]
        if not factor.any():
            continue
        bone = g["bones"][index]
        world = matrix(bone["world"])
        local = homogeneous @ matrix(bone["skinToBone"]).T
        live = (local @ world.T)[:, :3]
        result += live * factor
        if name not in drivers:
            continue
        parent = drivers[name]["parent"]
        anchors = [row for row in g["nodes"] if row["name"] == parent]
        require(len(anchors) == 1, f"Missing or ambiguous {parent}")
        nominal = matrix(anchors[0]["world"]) @ drivers[name]["local"]
        contribution = (live - (local @ nominal.T)[:, :3]) * factor
        delta += contribution
        chosen = np.isin(ids, ref["groups"][name])
        if chosen.sum() != len(ref["groups"][name]):
            require(allow_sparse, "Incomplete driver sample")
            continue
        offsets[name] = {"nodeZ": float(world[2, 3] - nominal[2, 3]),
                         "surfaceZ": float(np.median(contribution[chosen, 2]))}
    predicted = np.array([v["predictedWorld"] for v in g["vertices"] if v["predictedWorld"] is not None])
    deviation = float(np.max(np.abs(predicted - result)))
    tolerance = max(0.002, float(np.max(np.abs(predicted))) * np.finfo(np.float32).eps * 8)
    require(deviation <= tolerance, f"Geometry world reconstruction error {deviation:g}")
    controls = np.isin(ids, ref["groups"]["control"])
    require((controls.any() or allow_sparse) and not np.any(delta[controls]), "Driver leaked into control vertices")
    return dict(result_info, worldError=deviation, drivers=offsets)


def score(managed, reference, manifest):
    run = Path(read(managed)["run"])
    plan = read(run / "scenario.json")
    snapshots, geometry = {}, []
    morphs = sorted({m for ref in reference["surfaces"].values() for m in ref["deltas"]})
    for i, s in enumerate(plan["steps"]):
        if s["name"] in ("CLAW effective before", "CLAW effective after"):
            snapshots[s["name"]] = (i, morph_values(read(run / f"step-{i:03d}.json"), reference["sex"], morphs))
        if s["name"].startswith("CLAW surface "):
            geometry.append(i)
    start, a = snapshots["CLAW effective before"]
    end, b = snapshots["CLAW effective after"]
    require(a == b and geometry and start < min(geometry) <= max(geometry) < end, "SKEE or sampled root changed")
    handle = a[2]["runtimeHandle"]
    proof = evidence(managed, run, reference, runtime_handle=handle)
    proof["actor"] = a[2]
    traces, probe = defaultdict(list), {}
    for label, selection, frame, g in samples(managed, manifest, runtime_handle=handle):
        if selection is None:
            require(g["status"] == "inventory", "Missing inventory")
            continue
        name = selection["name"].casefold()
        ref, = [r for r in reference["surfaces"].values() if r["name"].casefold() == name]
        name = ref["name"]
        require(selection["indices"] == ref["indices"] and selection["topology"] is True,
                "Observation requested a different mesh probe")
        require(all(mesh["appCulled"] is False for mesh in g["matches"]), "Hidden gravity surface")
        point = measure(g, ref, reference["drivers"], a[1], allow_sparse=proof["route"] != "solver")
        if not traces[name]:
            probe[name] = {"indices": ref["indices"], "cpu": [v["cpuPosition"] for v in g["vertices"]]}
        if traces[name]:
            require(point["unresolvedSlots"] == traces[name][-1]["unresolvedSlots"], "Palette holes changed")
            require(point["path"] == traces[name][-1]["path"] and frame > traces[name][-1]["frame"],
                    "Repeated frame or replaced mesh")
        traces[name].append(dict(point, frame=frame, label=label))
    require(traces.keys() == reference["surfaces"].keys() and len(geometry) == sum(map(len, traces.values()))
            and min(map(len, traces.values())) >= 3, "Missing surface observations")
    stats = {}
    for name, rows in traces.items():
        stats[name] = {driver: {key: median(row["drivers"][driver][key] for row in rows)
                                for key in ("nodeZ", "surfaceZ")} for driver in rows[0]["drivers"]}
    proof["worldCoverage"] = {name: {"total": len(probe[name]["indices"]),
                                     "resolved": len(probe[name]["indices"]) - len(rows[0]["unresolvedVertices"])}
                              for name, rows in traces.items()}
    proof["completePalette"] = all(not rows[0]["unresolvedSlots"] for rows in traces.values())
    moving = reference["enabled"] if proof["route"] == "solver" else []
    proof["inactiveMaxGU"] = inactive_error(traces, moving)
    return {"run": run.name, "sex": reference["sex"], "enabled": reference["enabled"],
            "jointDampingZ": reference.get("jointDampingZ", .65 if reference["enabled"] else None),
            "preview": preview_inputs(run, plan["steps"]), "probe": probe,
            "evidence": proof, "files": reference["files"], "skeleton": reference["skeleton"],
            "supportFiles": reference.get("supportFiles", {}),
            "zero": reference["zero"], "morphs": a[1], "medians": stats, "samples": traces,
            "scope": "CPU skin pose relative to current parents; no post-shader or pixel observations"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("managed", "reference", "manifest", "out"):
        parser.add_argument("--" + arg, required=True, type=Path)
    control = parser.add_mutually_exclusive_group()
    control.add_argument("--zero-report", type=Path, help="Require downward motion versus this matched control")
    control.add_argument("--static-report", type=Path, help="Require the same CPU vertices as a plain installation")
    parser.add_argument("--baseline-report", type=Path, help="Compare to the previous damping on the same build")
    parser.add_argument("--preview-out", type=Path, help="Also export the measured Human JSON for MorphBench")
    args = parser.parse_args()
    report = score(args.managed, read(args.reference), args.manifest)
    if args.zero_report:
        report["gravityComparison"] = compare_zero(report, read(args.zero_report))
    if args.static_report:
        report["staticComparison"] = compare_static(report, read(args.static_report))
    if args.baseline_report:
        report["dampingComparison"] = compare_motion(report, read(args.baseline_report), damping=True)
    if args.preview_out:
        preview = report["preview"]
        require(preview.get("profileId") and preview["availability"] and 0 <= preview["actorWeight"] <= 1,
                "Profile, measured weight and explicit trait availability are required for replay")
        require(args.preview_out.resolve() != args.out.resolve() and not args.out.exists(), "Output already exists")
        with args.preview_out.open("x", encoding="utf-8") as stream:
            json.dump(preview, stream, indent=2, allow_nan=False)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
    print(json.dumps(report["medians"]))
