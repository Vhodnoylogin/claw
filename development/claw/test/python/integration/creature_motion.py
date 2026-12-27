"""MorphBench reference points and an Autotest scene for the two disposable actors."""
from __future__ import annotations

import numpy as np

from autotest_geometry import require, step, topology
from creature_fixture import PLUGIN, SPECIES

OBSERVER = "autotest.geometry-pass"
VERSION = "1.0.3"


def reference(bench, species):
    """Cover the strongest weighted vertex per bone plus distributed control points."""
    shape_name = {"wolf": "WolfREDUCED", "werewolf": "body"}[species]
    shape = bench.model.shape(shape_name)
    bones = bench.shape_bone_names(shape_name)
    require(len(set(bones)) == len(bones) and not bench.model.duplicate_shape_names, "Ambiguous shape")
    by_vertex = [{} for _ in range(shape.vertex_count)]
    selected = set()
    for index, name in enumerate(bones):
        values = shape.bone(name).weights
        if values:
            selected.add(int(max(values, key=values.get)))
        for row, weight in values.items():
            if weight:
                by_vertex[row][index] = float(weight)
    available = [i for i, weights in enumerate(by_vertex) if weights]
    selected.update(available[j] for j in np.linspace(0, len(available) - 1, 48, dtype=int))
    ids = sorted(selected)
    require(0 < len(ids) <= 128 and all(0 < len(by_vertex[i]) <= 4 for i in ids), "Invalid skinning")
    return dict(name=shape_name, vertices=shape.vertex_count, triangles=shape.triangle_count,
                topology=topology(shape.tris), indices=ids, weights=[by_vertex[i] for i in ids],
                bones=bones, binds={k: v.tolist() for k, v in shape.skin_to_bone.items()},
                rest=shape.verts[ids].tolist())


def inventory_match(rows, mesh):
    """Use the spelling interned by this game build and the observed path."""
    matches = [r for r in rows if r["name"].casefold() == mesh["name"].casefold()
               and r["vertexCount"] == mesh["vertices"] and r["triangleCount"] == mesh["triangles"]
               and r["skinned"] and not r["dynamic"]]
    require(len(matches) == 1, "Ambiguous or missing inventory match")
    return matches[0]["name"], matches[0]["path"]


def morph_reads(ref, names, label, *, effective=False):
    """Read exactly the channels that affect the TRI shape on this actor."""
    require(0 < len(names) <= 32 and len(set(names)) == len(names), "Invalid TRI channel list")
    if effective:
        yield dict(name="effective " + label, tool="inspect", timeout=20, observe=True,
                   args=dict(kind="world_observer", refs=[ref], actors=True,
                             skee=dict(refs=[ref], morphs=names)))
    for name in names:
        yield {"name": f"{label} own {name}", "tool": "papyrus", "timeout": 14,
               "args": dict(action="call", script="NiOverride", function="GetBodyMorph",
                            args=[dict(form=ref), name, "CLAW.Distribution"], timeoutMs=6000),
               "assert": [dict(path="called", equals=True)]}


def steps(edition, plugin_index, meshes, inventories=None):
    require(edition in ("se", "vr") and type(plugin_index) is int and 0 < plugin_index < 254,
            "Invalid test profile")
    vr = edition == "vr"
    prefix = plugin_index << 24
    ids = [prefix | 0x900 | i for i in range(2)]
    refs = [f"0x{actor:08X}" for actor in ids]
    offsets = ((-12., -147., 0.), (125., 15., 0.)) if vr else ((-260., 34., 0.), (-260., -140., 0.))
    plan = []

    def add(name, tool, args, **expected):
        item = dict(name=name, tool=tool, args=args, timeout=12)
        if expected:
            item["assert"] = [dict(path=k, equals=v) for k, v in expected.items()]
        else:
            item["observe"] = True
        plan.append(item)
        return item

    def call(name, method, args, target=None, **expected):
        params = dict(action="call", script="ObjectReference" if target else "Game",
                      function=method, args=args, timeoutMs=6000)
        if target:
            params["self"] = dict(form=target)
        add(name, "papyrus", params, called=True, **expected)

    def sample(i, label):
        mesh = meshes[SPECIES[i]]
        if inventories is None:
            item = step(SPECIES[i] + " " + label, actor=ids[i])
        else:
            name, path = inventory_match(inventories[SPECIES[i]], mesh)
            item = step(SPECIES[i] + " " + label, actor=ids[i], shape=name, path=path, indices=mesh["indices"])
        args = item["args"]
        args.update(extension=OBSERVER, version=VERSION)
        args["request"].setdefault("selection", {})["includeHavok"] = True
        item["assert"].extend([dict(path="result.actor.plugin", equals=PLUGIN),
                               dict(path="result.actor.localId", equals=0x900 + i)])
        plan.append(item)

    add("Check world observer", "inspect", dict(kind="world_observer", action="capabilities"))
    if not vr:
        call("Third person", "ForceThirdPerson", [])
    for i, ref in enumerate(refs):
        call("Resolve " + SPECIES[i], "GetFormFromFile", [0x900 + i, PLUGIN], **{"returned.formId": ref})
        call("Move " + SPECIES[i], "MoveTo", [{"form": "0x14"}, *offsets[i], False], ref)
    checks = {}
    for i, ref in enumerate(refs):
        for key, value in [("loaded3D", True), ("identity.sourcePlugin", PLUGIN),
                           ("identity.form", ref), ("baseForm", f"0x{prefix + 0x800 + i:08X}"),
                           ("cellForm", "0x0A01A5C6" if vr else "0x00032AE7"),
                           ("deleted", False), ("disabled", False)]:
            checks[f"refs.{i}.{key}"] = value
    add("Verify both witnesses", "inspect",
        dict(kind="world_observer", action="snapshot", refs=refs, timeoutMs=2600), **checks).update(
            poll=True, timeout=30)
    for i, ref in enumerate(refs):
        if inventories is None:
            sample(i, "inventory")
            continue
        for j in range(3):
            sample(i, f"idle {j}")
        if vr:
            add("Push " + SPECIES[i], "platform", dict(operation="object.perform", request=dict(
                action="push_fixture_actor", source="player",
                target=dict(plugin=PLUGIN, localId=f"{0x900 + i:06X}"), strength=2.5)))
        else:
            call("Push " + SPECIES[i], "PushActorAway", [{"form": ref}, 2.5], "0x00000014")
        for j in range(14):
            sample(i, f"motion {j}")
    if not vr:
        # Only for this disposable QASmoke fixture. The managed shutdown
        # still requires its own independent checks for a clear crosshair.
        call("Restore ordinary first person", "ForceFirstPerson", [])
        call("Check ordinary camera", "GetCameraState", [], returned=0)
        add("Face empty sky", "console", dict(action="exec", command="player.setangle x -65"))
        add("Check exit pitch", "camera", dict(action="get"))
        for j in range(3):
            add(f"Check free view {j}", "papyrus", dict(action="call", script="Game",
                function="GetCurrentCrosshairRef", args=[], timeoutMs=4500))
        add("Check settled pitch", "camera", dict(action="get"))
    return plan
