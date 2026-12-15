"""Build a private offline VR lookup probe on one of two exact XP32 inputs.

Place beside body_resource.py and rig_lookup.py, or pass --source-python.
No asset is embedded. No deployment, physics, tracking or rendering claim.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys


# Input/output pairs. Choosing a source never edits aliases or redistributes assets.
PINS = {
    "b64b614d06eb854512ef4a9d6b08777fe0f9580f47d495d20db16dabb9fc2dd0":
        "55f32bdafbd6b129eabf1d62b3ae80c441f9084e975f991c3060ff66239f62f3",
    "cf437c111391a3be08e411c63596a5116acb966cd26fdd072f3e691919fa4e5b":
        "a5054f385eefc691c3f82b565ad32ef1a6f39e18564c36088a7e451d2b160167",
}
PARENT = "CME L Hand [LHnd]"
PARENT_ID = 349
CHILDREN = (350, 358, 366, 374, 382, 390)
MARKER = "SHIELD"
ADDED_ID = 490


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def marker(name_index):
    # NiObjectNET + NiAVObject + NiNode. Identity pose, flags of ordinary
    # XP32 attachment leaves, no extra data, controller, collision or children.
    return (struct.pack("<IIiI", name_index, 0, -1, 0x8000E)
            + struct.pack("<3f", 0., 0., 0.)
            + struct.pack("<9f", 1., 0., 0., 0., 1., 0., 0., 0., 1.)
            + struct.pack("<fiII", 1., -1, 0, 0))


def verify(original, candidate, nif_class):
    old, new = nif_class(original), nif_class(candidate)
    require(len(candidate) == len(original) + 100 and new.bytes() == candidate, "Invalid container")
    require(old.footer == new.footer and old.type_names == new.type_names and
            old.kinds == new.kinds[:-1] and new.kind(ADDED_ID) == "NiNode", "Unexpected type change")
    require(old.strings + [MARKER.encode("ascii")] == new.strings, "Unexpected string change")
    require(len(new.blocks) == ADDED_ID + 1 and
            [i for i, b in enumerate(old.blocks) if b != new.blocks[i]] == [PARENT_ID],
            "Unexpected source block change")
    before, after = old.blocks[PARENT_ID], new.blocks[PARENT_ID]
    require(after[:72] == before[:72] and after[104:] == before[100:] and
            struct.unpack_from("<8I", after, 72) == (7, *CHILDREN, ADDED_ID),
            "Parent or previous child order changed")
    fields = struct.unpack("<IIiI3f9ffiII", new.blocks[ADDED_ID])
    require(fields == (364, 0, -1, 0x8000E, 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0., 1.,
                       1., -1, 0, 0), "Marker must be an empty identity node")
    new.blocks[PARENT_ID] = before
    new.kinds.pop()
    new.blocks.pop()
    new.strings.pop()
    require(new.bytes() == original, "Inverse did not restore input")
    require(PINS.get(digest(original)) == digest(candidate), "Unreviewed output hash")


def generate(original, nif_class):
    require(digest(original) in PINS, "Unreviewed input hash")
    model = nif_class(original)
    require(model.bytes() == original and len(model.blocks) == ADDED_ID, "Unexpected source")
    block = model.blocks[PARENT_ID]
    index, extras = struct.unpack_from("<II", block)
    require(model.kind(PARENT_ID) == "NiNode" and model.strings[index] == PARENT.encode("ascii")
            and extras == 0 and len(block) == 104
            and struct.unpack_from("<8I", block, 72) == (6, *CHILDREN, 0), "Unexpected parent")
    require(all(s.lower() != MARKER.lower().encode("ascii") for s in model.strings), "Duplicate marker")
    name_id = model.name(MARKER)
    require(name_id == 364 and model.append("NiNode", marker(name_id)) == ADDED_ID, "Wrong marker ID")
    model.blocks[PARENT_ID] = (block[:72] + struct.pack("<I", 7) + block[76:100]
                                + struct.pack("<I", ADDED_ID) + block[100:])
    output = model.bytes()
    verify(original, output, nif_class)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-python", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--skeleton", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--pynifly", type=Path)
    parser.add_argument("--morphbench", type=Path)
    parser.add_argument("--body", type=Path, action="append", default=[])
    args = parser.parse_args()
    root = args.source_python.resolve(strict=True)
    sys.path[:0] = [str(root / "vr"), str(root / "build-tools")]
    from body_resource import dependencies, safe_output, sha256
    from head_split import Nif
    from rig_lookup import body_influences, graph, trace_left_arm

    src = args.skeleton.resolve(strict=True)
    input_pins = {str(p.resolve(strict=True)): sha256(p) for p in (src, *args.body)}
    directory = safe_output(args.out_dir, [src, *args.body])
    data = src.read_bytes()
    output = generate(data, Nif)
    mb = args.morphbench.resolve(strict=True) if args.morphbench else None
    api, table_reader, _, dep_pins = dependencies(args.pynifly, mb)
    before = api.NifFile(str(src))
    old = graph(before)
    require(len(old) == 345 and MARKER not in old, "Native source graph mismatch")
    require(before.nodes[PARENT].id == PARENT_ID, "Native parent mismatch")
    bodies = [api.NifFile(str(p.resolve())) for p in args.body]
    weights = body_influences(bodies)
    require(set(weights).issubset(old) and not weights.get(MARKER), "Unknown weighted nodes")
    directory.mkdir(parents=True, exist_ok=False)
    file = directory / "skeleton.nif"
    with file.open("xb") as stream:
        stream.write(output)
    verify(data, file.read_bytes(), Nif)
    after = api.NifFile(str(file))
    new = graph(after)
    require(new == {**old, MARKER: PARENT} and trace_left_arm(old) == trace_left_arm(new),
            "Native parent graph or arm lookup changed")
    for name, node in before.nodes.items():
        post = after.nodes[name]
        require(node.id == post.id and bytes(node.transform) == bytes(post.transform)
                and bytes(node.global_transform) == bytes(post.global_transform),
                "Node ID or transform changed for " + name)
    require(after.nodes[MARKER].id == ADDED_ID and
            bytes(after.nodes[MARKER].global_transform) == bytes(after.nodes[PARENT].global_transform),
            "Native marker mismatch")
    table = table_reader(file)
    require(table.consistent() and table.block_count == 491 and table.sizes[PARENT_ID] == 108
            and table.sizes[ADDED_ID] == 80, "Morphbench readback failed")
    require(all(sha256(k) == v for k, v in {**input_pins, **dep_pins}.items()), "Input changed")
    receipt = dict(status="offline-diagnostic-only", inputs=input_pins, dependencies=dep_pins,
                   sourceSha256=sha256(__file__), outputSha256=sha256(file), outputBytes=len(output),
                   oldNodes=len(old), newNodes=len(new), addedNode=ADDED_ID, parent=PARENT_ID,
                   unchangedSourceBlocks=489, inverseAndNativeGraphVerified=True,
                   aliasesRenamed=0, bodyInputsChecked=len(bodies), armSelection=trace_left_arm(new))
    (directory / "proof.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(file, receipt["outputSha256"])


if __name__ == "__main__":
    main()
