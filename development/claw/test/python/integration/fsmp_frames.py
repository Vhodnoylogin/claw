"""PostStep joint offsets for the CLAW stock FSMP route in Autotest FSMP 1.0.1."""
from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from autotest_geometry import PREFIX, digest, read, require
from gravity_evidence import observed_steps


def centers(document):
    """CLAW uses translations and an identity basis. Refuse unsupported frames."""
    offsets = {}
    for bone in document.findall("bone"):
        key = bone.attrib["name"]
        require(key not in offsets, "Ambiguous bone")
        require(len(bone.findall("centerOfMassTransform")) <= 1, "Ambiguous center of mass")
        transform = bone.find("centerOfMassTransform")
        if transform is None:
            offsets[key] = np.zeros(3)
            continue
        require([n.tag for n in transform] == ["basis", "origin"]
                and [float(transform[0].attrib[k]) for k in "xyzw"] == [0, 0, 0, 1],
                "Unsupported center of mass")
        offsets[key] = np.asarray([float(transform[1].attrib[k]) for k in "xyz"])
        require(np.isfinite(offsets[key]).all(), "Invalid center of mass")
    return offsets


def frame_error(actual, node_matrix, center, scale):
    """Compare an unscaled reference in node space to Bullet's local COM frame."""
    node = np.asarray(node_matrix, dtype=float)
    rotation = np.asarray(actual["rotation"], dtype=float)
    translation = np.asarray(actual["translation"], dtype=float)
    require(node.shape == (4, 4) and rotation.shape == (3, 3) and translation.shape == center.shape == (3,)
            and np.isfinite(scale) and scale > 0 and np.isfinite(center).all()
            and np.isfinite(translation).all() and np.isfinite(node).all()
            and np.array_equal(node[3], [0., 0., 0., 1.]), "Bad frame")
    for r in (rotation, node[:3, :3]):
        require(np.isfinite(r).all() and np.linalg.det(r) > 0 and
                np.allclose(r.T @ r, np.eye(3), atol=2e-5, rtol=0), "Non-rigid joint frame")
    u, _, vt = np.linalg.svd(rotation.T @ node[:3, :3])
    turn = np.degrees(np.arccos(np.clip(((u @ vt).trace() - 1) / 2, -1., 1.)))
    delta = scale * (node[:3, 3] - center) - translation
    return float(np.linalg.norm(delta)), float(turn)


def compare_frames(managed, reference, xml, actor_scale, runtime_handle):
    physics = reference["physics"]
    require(digest(xml) == physics["sha256"], "Different motion XML")
    center = centers(ET.parse(xml).getroot())
    rows = physics["setup"]["joints"]
    require(rows and all(rows), "Missing reference frame")
    frames = {tuple(j["frames"][k]["body"] for k in "ab"): j["frames"] for j in rows}
    require(len(frames) == len(rows), "Indistinguishable joints")
    run = Path(read(managed)["run"])
    measurements = []
    for data in observed_steps(managed, run, runtime_handle, ("1.0.1",)):
        packet = data["fsmp"]
        bodies = {b["bodyIndex"]: b for b in packet["bodies"]}
        require(len(bodies) == packet["bodyCount"] == len(packet["bodies"]), "Ambiguous body")
        seen, errors = set(), []
        for joint in packet["constraints"]:
            pair = tuple(PREFIX.sub("", joint[side]["node"]) for side in "ab")
            require(joint["enabled"] and pair in frames and pair not in seen and joint["frameSource"]
                    == "hdtSMP64.PostStep.btGeneric6DofSpring2Constraint", "Unexpected FSMP joint")
            seen.add(pair)
            for side, name in zip("ab", pair, strict=True):
                end = joint[side]
                body = bodies[end["bodyIndex"]]
                require(body["actor"] == end["actor"] == 20 and body["node"] == end["node"]
                        and body["perspective"] == end["perspective"] == "third-person"
                        and body["runtimeHandle"] == end["runtimeHandle"] == runtime_handle,
                        "Wrong endpoint owner")
                errors.append(frame_error(joint["frameOffset" + side.upper()],
                                          frames[pair][side]["matrix"], center[name], actor_scale))
        require(seen == frames.keys(), "Missing joint")
        measurements.append(dict(step=packet["step"], ends=len(errors), maxGU=max(a for a, _ in errors),
                                 maxDegrees=max(b for _, b in errors)))
    require(len(measurements) >= 3, "Too few complete solver steps")
    return measurements
