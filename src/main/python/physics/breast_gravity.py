"""Stage a paired FSMP breast-gravity trial for an existing female CLAW setup."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np

import fsmp_motion as fsmp
from breast_rig import matrix


P1_BONES = fsmp.common.source.BREAST_NODES
XML_PATH = fsmp.XML_ROOT + "CLAWMotionFemale.xml"
BREAST_MORPH = "CLAWTorsoBreastSize"
GRAVITY_FACTOR = 0.25
FORWARD_CENTER_OF_MASS = (0.0, 2.0, 0.0)


def render_trial(tail_xml, gravity_factor, center_of_mass):
    """Keep the original tail settings and add the two existing P1 branches."""
    if not math.isfinite(gravity_factor) or not 0.0 <= gravity_factor <= 1.0:
        raise ValueError("FSMP gravity factor must be finite and in [0, 1]")
    rig, _ = fsmp._load_rig()
    full_chains = rig.core_chains(fsmp.common.source.NODES, P1_BONES)
    tail = tuple(chain for chain in full_chains if chain[0] == "Tails")
    breasts = tuple(chain for chain in full_chains if chain[1][0] in P1_BONES)
    rig.validate_core(tail_xml, tail)
    root = ET.fromstring(tail_xml)
    original_tail = tuple(rig.signature(item) for item in root)

    # Start from the earlier motion adapter's explicit PreBreast frames and mass.
    references = ET.fromstring(fsmp.render_xml(breast=True))
    for anchor, (node,), _ in breasts:
        root.append(references.find(f"bone[@name='{anchor}']"))
        bone = references.find(f"bone[@name='{node}']")
        bone.find("gravity-factor").text = format(gravity_factor, ".9g")
        mass_frame = ET.SubElement(bone, rig.COM)
        ET.SubElement(mass_frame, "basis", x="0", y="0", z="0", w="1")
        ET.SubElement(mass_frame, "origin", {axis: format(value, ".9g")
                                           for axis, value in zip("xyz", center_of_mass[node], strict=True)})
        root.append(bone)
        joint = references.find(f"generic-constraint[@bodyB='{node}']")
        for parameter, values in (("linearLowerLimit", ("-.75",) * 3), ("linearUpperLimit", (".75",) * 3),
                                  ("angularLowerLimit", ("-.18", "-.025", "-.025")),
                                  ("angularUpperLimit", (".18", ".025", ".025")),
                                  ("linearStiffness", ("8",) * 3), ("angularStiffness", ("72",) * 3),
                                  ("linearDamping", (".65",) * 3), ("angularDamping", (".65",) * 3)):
            joint.find(parameter).attrib.update(zip("xyz", values, strict=True))
        root.append(joint)

    ET.indent(root)
    payload = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    rig.validate_core(payload, tail + breasts, center_of_mass=P1_BONES)
    if tuple(rig.signature(item) for item in list(root)[:len(original_tail)]) != original_tail:
        raise ValueError("Original tail parameters changed")
    return payload


def inspect_mass_frames(nif, label):
    """Place both centers of mass in front of their own breast bone in model space."""
    frames = {}
    for bone in P1_BONES:
        node = nif.nodes[bone]
        if node.parent is None or node.parent.name != bone.replace("Breast P1", "PreBreast P1"):
            raise ValueError(f"{label}: incorrect P1 parent for {bone}")
        frame, parent = matrix(node.global_transform), matrix(node.parent.global_transform)
        rotation = frame[:3, :3]
        if (not np.isfinite(frame).all() or not np.isfinite(parent).all() or
                not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-5, rtol=0) or
                np.linalg.det(rotation) <= 0 or parent[0, 0] < .99):
            raise ValueError(f"{label}: unexpected local pitch frame for {bone}")
        local = rotation.T @ FORWARD_CENTER_OF_MASS
        lever = frame[:3, 3] + rotation @ local - parent[:3, 3]
        if lever[1] <= 0:
            raise ValueError(f"{label}: center of mass does not pitch this breast down under gravity")
        frames[bone] = {"localCenterOfMass": local.tolist(), "modelPreBreastToMass": lever.tolist()}
    return frames


def inspect_endpoint(nif, morphs, label):
    hook = nif.root.get_extra_data(blockname="NiStringExtraData", name=fsmp.HOOK)
    if hook is None or hook.string_data != XML_PATH:
        raise ValueError(f"{label} is not bound to the existing female FSMP XML")
    coverage = fsmp.common.inspect_body(nif, fsmp.common.source.NODES[4:] + P1_BONES, label)
    shapes = {shape.name: shape for shape in nif.shapes}
    if not set(morphs) <= set(shapes) or len(shapes) != len(nif.shapes):
        raise ValueError(f"{label} has missing or duplicate TRI shapes")
    overlap = {}
    for name, fields in morphs.items():
        offsets = fields.get(BREAST_MORPH, ())
        shape = shapes[name]
        if any(not 0 <= index < len(shape.verts) or not all(map(math.isfinite, delta))
               for index, delta in offsets):
            raise ValueError(f"{label} has a breast delta outside the mesh or finite range")
        if offsets:
            changed_vertices = {index for index, _ in offsets}
            overlap[name] = {bone: sum(weight > 0 and index in changed_vertices
                                       for index, weight in shape.bone_weights.get(bone, ()))
                             for bone in P1_BONES}
    if not all(overlap.get("head", {}).get(bone) for bone in P1_BONES):
        raise ValueError(f"{label} must have bilateral breast morph and P1 weight support on head")
    return {"weights": coverage, "breastMorphOverlap": overlap, "massFrames": inspect_mass_frames(nif, label)}


def build(female_xml, female0, female1, tri, pynifly, out, *, gravity_factor=GRAVITY_FACTOR):
    if gravity_factor == 0:
        raise ValueError("The trial factor must differ from the zero-gravity control")
    out = fsmp.common.source.destination(out)
    files = {"tailXml": female_xml, "female0": female0, "female1": female1, "tri": tri}
    pins = {role: fsmp.common.pin(path) for role, path in files.items()}
    api, dependencies = fsmp.common.load_pynifly(pynifly)
    reader = (pynifly / "tri/tripfile.py").resolve(strict=True)
    dependencies.append(fsmp.common.pin(reader))
    spec = importlib.util.spec_from_file_location("claw_gravity_tripfile", reader)
    tripfile = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tripfile)
    morphs = tripfile.TripFile.from_filepath(str(tri)).shapes
    endpoints = {role: inspect_endpoint(api.NifFile(str(files[role])), morphs, role)
                 for role in ("female0", "female1")}
    center_of_mass = {bone: endpoints["female0"]["massFrames"][bone]["localCenterOfMass"] for bone in P1_BONES}
    if any(not np.allclose(endpoints["female1"]["massFrames"][bone]["localCenterOfMass"], local, atol=1e-5, rtol=0)
           for bone, local in center_of_mass.items()):
        raise ValueError("The two weight endpoints require different FSMP mass frames")
    tail_xml = female_xml.read_bytes()
    control = render_trial(tail_xml, 0.0, center_of_mass)
    gravity = render_trial(tail_xml, gravity_factor, center_of_mass)
    fsmp.common.unchanged([*pins.values(), *dependencies])

    out.mkdir(parents=True)
    variants = {}
    for name, payload, factor in (("control", control, 0.0), ("gravity", gravity, gravity_factor)):
        path = out / name / XML_PATH
        path.parent.mkdir(parents=True)
        with path.open("xb") as stream:
            stream.write(payload)
        variants[name] = {"gravityFactor": factor, "xml": fsmp.common.pin(path)}
        if variants[name]["xml"]["sha256"] != hashlib.sha256(payload).hexdigest():
            raise ValueError(f"{name} trial XML readback differs")
    receipt = {
        "schema": "claw-breast-gravity-trial/1",
        "inputs": pins,
        "endpoints": endpoints,
        "overlays": variants,
        "gameValidated": False,
    }
    (out / "trial.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("female-xml", "female0", "female1", "tri", "pynifly", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--gravity-factor", type=float, default=GRAVITY_FACTOR)
    args = parser.parse_args(argv)
    try:
        build(**vars(args))
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
