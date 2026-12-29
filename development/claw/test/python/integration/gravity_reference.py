"""Build SE gravity control points with MorphBench before any game run."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

import numpy as np

from autotest_geometry import digest, require, topology

BELLY = ("CLAW Belly Motion", "CLAW Belly Lower Motion")
BREAST = ("NPC L Breast P1", "NPC R Breast P1")
DRIVERS = BELLY + BREAST
MESH = Path("Meshes/Actors/WerewolfBeast/Character Assets")
GRAVITY = MESH.parent / "CLAW/Gravity"
PLUGIN = Path("SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW")
CHEST = "body_CLAWChest"
SURFACES = ("body", "fur_belly", CHEST, "fur_chest")
MORPHS = ("CLAWTorsoBellyRound", "CLAWTorsoBreastSize")


def gravity_options(sex, abdomen, breast):
    abdomen_nodes = BELLY if sex == "female" else BELLY[:1]
    return (abdomen_nodes if abdomen else ()) + (BREAST if breast and sex == "female" else ())


def joint_damping(path):
    """One consistent Z coefficient on all constraints. Bone damping is unrelated."""
    values = {tuple(j.find("linearDamping").get(axis) for axis in "xyz")
              for j in ET.parse(path).findall("generic-constraint")}
    require(len(values) == 1 and next(iter(values)) in
            {("0.65", "0.65", "0.65"), ("0.65", "0.65", "0.8")}, "Unexpected joint damping")
    return float(values.pop()[2])


def setup_pose(preview, hkx):
    source = preview.get("fsmp_reference", {})
    require(source.get("state") == "ready" and source.get("sha256") == digest(hkx)
            and source.get("matched", 0) > 0, "The animation reference is unavailable or has a different hash")
    joints = []
    for record in preview["records"]:
        setup = record.get("attachment_setup", record)
        frames, projection = setup.get("setup_node_joint_frames"), setup.get("setup_on_nif")
        if setup is not record:
            guide = record["mesh_guide"]
            require(setup["binding"] == guide["binding"] and setup["nifSha256"] == guide["nifSha256"]
                    and setup["parents"][record["body_b"]]["block"] == guide["block"],
                    "Attached guide and mesh identity differ")
        if not frames and not projection:
            require(record["body_b"] in BELLY and record.get("mesh_guide"), "Missing setup pose")
            joints.append(None)  # Only a mesh guide is available for this constraint.
            continue
        require(frames and projection and projection.get("side") in ("a", "b")
                and np.isfinite([projection["shift_gu"], projection["turn_deg"]]).all(),
                "Incomplete setup projection")
        for side in ("a", "b"):
            matrix = np.asarray(frames[side]["matrix"])
            require(frames[side]["body"] == record["body_" + side] and matrix.shape == (4, 4)
                    and np.isfinite(matrix).all() and np.allclose(matrix[3], [0, 0, 0, 1]),
                    "Invalid FSMP joint frame")
        joints.append({"projection": projection, "frames": frames, "attachments": setup.get("parents", {})})
    return {"source": source, "joints": joints}


def physics(bench, directory, sex, enabled, zero, hkx=None, *, fallback=False):
    from presenters.physics_document import parse_document

    xml = PLUGIN / ("CLAWAnatomyFemale.xml" if sex == "female" else "CLAWAbdomenTrial.xml")
    path = directory / xml
    if not enabled:
        require(not bench.model.fsmp_bindings and path.is_file() == fallback, "Invalid static body or XML")
        return None
    require(bench.model.fsmp_bindings == (xml.as_posix(),), "Wrong FSMP binding")
    raw = path.read_bytes()
    doc = parse_document("fsmp", raw.decode("utf-8"), source_name=path.name)
    require(not doc["warnings"], "MorphBench could not parse the selected gravity document")
    bench.physics_replace(doc)
    require(bench.physics_export("fsmp").encode("utf-8") == raw, "FSMP round trip changed the XML")
    preview = bench.physics_envelopes("fsmp")
    pairs = [(j["body_a"], j["body_b"]) for j in preview["records"]]
    tree = ET.fromstring(raw)
    require(pairs == [(e.get("bodyA"), e.get("bodyB")) for e in tree.findall("generic-constraint")]
            and {b for _, b in pairs} == set(enabled), "Unexpected joint or missing gravity driver")
    dynamic = {b.get("name"): float(b.findtext("gravity-factor")) for b in tree.findall("bone")
               if float(b.findtext("mass", "0")) > 0}
    require(dynamic == dict.fromkeys(enabled, 0. if zero else 1.), "Gravity control or activated bones differ")
    for joint, element in zip(preview["records"], tree.findall("generic-constraint"), strict=True):
        require(joint["range_supported"] and joint["frame_supported"], "Unsupported joint")
        for key in ("linear", "angular"):
            axes = joint[key]
            for axis, value in zip("xyz", axes, strict=True):
                limits = [float(element.find(key + side + "Limit").get(axis)) for side in ("Lower", "Upper")]
                require(value["axis"] == axis and np.array_equal(np.float32(limits), [value["lower"], value["upper"]])
                        and (value["status"] == "unconstrained") == (limits[0] > limits[1]), "Joint limits differ")
    # XP32 does not contain the two mesh-owned belly nodes. Require the model guide
    # for them rather than silently interpreting a missing skeleton frame as zero.
    mesh_frames = bench.fsmp_mesh_source()["frames"]
    for row in preview["records"]:
        name = row["body_b"]
        if name in BELLY:
            guide = row.get("mesh_guide", {})
            require(name in mesh_frames and guide.get("block") == mesh_frames[name]["block"]
                    and guide.get("nifSha256") == bench.model.source_sha256
                    and guide.get("binding") == xml.as_posix()
                    and any(line["record"] == row["id"] for line in preview.get("mesh_lines", [])),
                    f"No mesh guide for {name}")
        else:
            require(name in bench.rig.matrices and "world_origin" in row
                    and any(line["record"] == row["id"] for line in preview["lines"]), f"No XP32 guide for {name}")
    require(all(w["code"] == "missing_frame" and any(r["id"] == w["record"] and r["body_b"] in BELLY
                for r in preview["records"]) for w in preview["warnings"]), "Unexpected FSMP preview warning")
    require(bench.physics_evidence()["scope"] == "offline_authoring", "Unexpected authoring scope")
    result = {"sha256": digest(path), "file": xml.as_posix(), "joints": pairs, "gravity": dynamic,
              "meshGuides": [n for n in enabled if n in mesh_frames], "skeletonLines": len(preview["lines"]),
              "meshLines": len(preview.get("mesh_lines", []))}
    if hkx:
        result["setup"] = setup_pose(preview, hkx)
    return result


def reference(bench, name):
    shape = bench.model.shape(name)
    bones = bench.shape_bone_names(name)
    require(len(bones) == len(set(bones)) and not bench.model.duplicate_shape_names, "Ambiguous NIF palette")
    weights = np.zeros((shape.vertex_count, len(bones)))
    for i, bone in enumerate(bones):
        for vertex, value in shape.bone(bone).weights.items():
            weights[vertex, i] = value
    targets = {b: weights[:, bones.index(b)] for b in DRIVERS if b in bones}
    groups = {}
    for bone, values in targets.items():
        ids = np.argsort(-values, kind="stable")[:12]
        require(np.all(values[ids] > 0), "Driver lacks skin support " + bone)
        groups[bone] = ids.tolist()
    untouched = np.flatnonzero((weights.sum(axis=1) > 0) & (sum(targets.values()) == 0))
    require(len(untouched) >= 3, "Missing unweighted control region")
    groups["control"] = untouched[np.linspace(0, len(untouched) - 1, 3, dtype=int)].tolist()
    for morph in MORPHS:
        m = bench.morph_set.get(name, morph)
        if m is not None and len(m.indices):
            groups[morph] = np.asarray(m.indices)[np.argsort(-np.linalg.norm(m.offsets, axis=1))[:4]].tolist()
    ids = sorted({int(i) for group in groups.values() for i in group})
    packed = [{int(i): float(v) for i, v in enumerate(row) if v} for row in weights[ids]]
    require(len(ids) <= 128 and all(0 < len(row) <= 4 for row in packed), "Incompatible Geometry selection")
    deltas = {}
    for morph in bench.morphs():
        item = bench.morph_set.get(name, morph)
        if item is not None:
            delta = np.zeros_like(shape.verts)
            item.accumulate(delta, 1.)
            if np.any(delta[ids]):
                deltas[morph] = delta[ids].tolist()
    return dict(name=name, vertices=shape.vertex_count, triangles=shape.triangle_count,
                topology=topology(shape.tris), indices=ids, groups=groups, weights=packed, bones=bones,
                binds={b: frame.tolist() for b, frame in shape.skin_to_bone.items()},
                rest=shape.verts[ids].tolist(), deltas=deltas)


def rest_frames(bench, drivers):
    graph = bench.model.rest_nodes
    nodes = {node.name: node for node in graph.values() if node.name in drivers}
    require(set(nodes) == set(drivers) and not bench.model.scene_graph_issues, "Missing rig node")
    rest = {}
    for name, node in nodes.items():
        parent, = node.parents
        parent_name = graph[parent].name
        local = node.local
        if name in bench.rig.matrices:
            local = np.linalg.inv(bench.rig.matrices[parent_name]) @ bench.rig.matrices[name]
        rest[name] = {"parent": parent_name, "local": local.tolist()}
    return rest


def check_poses(bench, refs, enabled):
    """Inject a known displacement into one bone at a time. No solver prediction."""
    frames = {n.name: n.world for n in bench.model.rest_nodes.values() if n.world is not None}
    frames.update(bench.rig.matrices)
    maximum = 0.
    for value in (0., .5, 1.):
        bench.set_sliders({k: value for k in MORPHS if k in bench.morphs()}, replace=True)
        for name, ref in refs.items():
            shape = bench.model.shape(name)
            vertices = bench.deformed(name)
            ids = ref["indices"]
            goal = np.array(ref["rest"])
            for morph, delta in ref["deltas"].items():
                if morph in MORPHS:
                    goal += np.array(delta) * value
            require(np.allclose(vertices[ids], goal, atol=0.00003, rtol=0), "Different TRI deformation " + name)
            require(shape.pose_map(frames) is not None, "Incomplete rest palette " + name)
            before = shape.posed(vertices, frames)[ids]
            for bone in enabled:
                if bone not in ref["groups"]:
                    continue
                moved = frames[bone].copy()
                moved[2, 3] -= 1.
                shift = shape.posed(vertices, {**frames, bone: moved})[ids] - before
                slot = ref["bones"].index(bone)
                expected = np.zeros_like(shift)
                expected[:, 2] = [-row.get(slot, 0.) / sum(row.values()) for row in ref["weights"]]
                error = float(np.max(np.abs(shift - expected)))
                require(error < 0.00005, f"MorphBench skin response differs for {name}/{bone} by {error}")
                maximum = max(maximum, error)
    return maximum


def model_files(directory, sex, installed, fallback):
    """The ordinary models are used until the stock provider signals readiness."""
    ordinary = [MESH / f"{sex}{kind}_{weight}.nif"
                for kind in ("PlayerWerewolf", "bodywerewolf") for weight in (0, 1)]
    private = [GRAVITY / f"{sex}bodywerewolf_{weight}.nif" for weight in (0, 1)]
    require(all((directory / p).is_file() == bool(installed) for p in private),
            "Missing or unexpected provider-specific model")
    require(not fallback or installed, "Fallback requires an installed option for this sex")
    def endpoints(names):
        hashes = {p.as_posix(): digest(directory / p) for p in names}
        require(len(set(hashes.values())) == 1, "NIF aliases or endpoints differ")
        return hashes
    static = endpoints(ordinary)
    if not installed:
        return ordinary[0], static, {}
    dynamic = endpoints(private)
    require(set(static.values()).isdisjoint(dynamic.values()), "Static body replaced by motion model")
    if fallback:
        xml = PLUGIN / ("CLAWAnatomyFemale.xml" if sex == "female" else "CLAWAbdomenTrial.xml")
        dynamic[xml.as_posix()] = digest(directory / xml)
        return ordinary[0], static, dynamic
    return private[0], dynamic, static


def build(directory, sex, skeleton, morphbench, settings, *, abdomen=False, breast=False, zero=False, hkx=None,
          fallback=False):
    sys.path.insert(0, str(morphbench))
    from morphbench import Config, MorphBench

    config = Config(settings)
    config.set("pynifly", str(morphbench.parent / "launcher/vendor/io_scene_nifly"))
    bench = MorphBench(config)
    installed = gravity_options(sex, abdomen, breast)
    enabled = () if fallback else installed
    require(enabled or not zero, "A zero-gravity control requires a selected solver model")
    model, files, support = model_files(directory, sex, installed, fallback)
    tri = directory / MESH / f"{sex}bodywerewolf.tri"
    files[tri.relative_to(directory).as_posix()] = digest(tri)
    bench.open(directory / model, tri, skeleton)
    if hkx:
        bench.open_ragdoll(hkx)
    require(set(bench.model.body_tri_bindings) == {str(tri.relative_to(directory / "Meshes")).lower().replace("/", "\\")}
            and bench.morph_binding()["triSha256"] == digest(tri), "Unexpected TRI binding")
    config_data = physics(bench, directory, sex, enabled, zero, hkx, fallback=fallback)
    if config_data:
        files[config_data["file"]] = config_data["sha256"]
    refs = {name: reference(bench, name) for name in SURFACES}
    drivers = [n for n in DRIVERS if any(n in r["groups"] for r in refs.values())]
    require(set(enabled) <= set(drivers), "Missing weighted motion driver")
    rest = rest_frames(bench, drivers)
    if config_data and hkx:
        for joint in config_data["setup"]["joints"]:
            for node, origin in (joint or {}).get("attachments", {}).items():
                require(rest[node]["parent"] == origin["parent"], "Attachment differs from the NIF parent")
    for bone in enabled:
        for shape in (("body", "fur_belly") if bone in BELLY else (CHEST, "fur_chest", "fur_belly")):
            require(bone in refs[shape]["groups"], f"No {bone} weights on {shape}")
    damping = joint_damping(directory / next(p for p in files | support if p.endswith(".xml"))) if installed else None
    return {"sex": sex, "enabled": enabled, "zero": zero, "files": files, "skeleton": digest(skeleton),
            "jointDampingZ": damping,
            "installed": installed, "supportFiles": support, "fallback": fallback,
            "controls": [0., .5, 1.], "physics": config_data, "drivers": rest,
            "surfaces": refs, "poseError": check_poses(bench, refs, enabled)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("installed", "skeleton", "morphbench", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--sex", required=True, choices=("male", "female"))
    parser.add_argument("--hkx", type=Path, help="Check the FSMP animation reference with a compatible MorphBench")
    for key in ("abdomen", "breast", "zero", "fallback"):
        parser.add_argument("--" + key, action="store_true")
    args = parser.parse_args()
    data = build(args.installed, args.sex, args.skeleton, args.morphbench, args.out.with_suffix(".settings.json"),
                 abdomen=args.abdomen, breast=args.breast, zero=args.zero, hkx=args.hkx, fallback=args.fallback)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, allow_nan=False, indent=2)
    print(json.dumps({k: data[k] for k in ("sex", "enabled", "poseError", "physics")}))
