"""CLAW mesh identity and pose checks over the shared Skyrim Autotest Geometry observer."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np

EXTENSION = "autotest.geometry"
VERSION = "1.0.2"
PREFIX = re.compile(r"^hdtSSEPhysics_AutoRename_Armor_[0-9A-F]{8} ")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def topology(faces):
    """Independent NIF fingerprint in the observer's cyclic, winding-sensitive convention."""
    rows = np.asarray(faces, dtype=np.int64)
    require(rows.ndim == 2 and rows.shape[1] == 3 and len(rows)
            and rows.min() >= 0 and rows.max() < 65535, "Invalid NIF triangles")
    order = (rows.argmin(axis=1)[:, None] + np.arange(3)) % 3
    rows = np.take_along_axis(rows, order, axis=1)
    value = 14695981039346656037
    for byte in rows[np.lexsort(rows.T[::-1])].astype("<u2").tobytes():
        value = ((value ^ byte) * 1099511628211) & 0xffffffffffffffff
    return f"{value:016x}"


def step(label, *, actor=20, shape=None, indices=(), nodes=(), path=None):
    require(type(actor) is int and 0 < actor < 2**32, "Invalid actor reference")
    request = {"targetFormId": actor}
    if shape:
        require(0 < len(indices) <= 128 and all(type(i) is int and 0 <= i <= 65534 for i in indices)
                and len(set(indices)) == len(indices), "Invalid vertex selection")
        require(len(nodes) <= 32 and all(isinstance(n, str) and n for n in nodes)
                and len(set(nodes)) == len(nodes), "Invalid node selection")
        selection = {"name": shape, "indices": list(indices), "topology": True}
        if nodes:
            selection["nodes"] = list(nodes)
        if path:
            selection["path"] = path
        request["selection"] = selection
    else:
        require(not (indices or nodes or path), "Inventory cannot select vertices")
    return {"name": label, "tool": "test-extension", "timeout": 20,
            "args": {"extension": EXTENSION, "version": VERSION, "operation": "sample", "request": request},
            "assert": [{"path": "result.actor.form", "equals": actor},
                       {"path": "result.truncated", "equals": False},
                       {"path": "result.geometry.status", "equals": "available" if shape else "inventory"}]}


def extension_records(managed, manifest, extension, version, *, edition="se", actor=20, runtime_handle=None,
                      select_actor=False):
    """Check one provider's ordered observations against its manifest and managed session."""
    receipt = read(managed)
    run = Path(receipt["run"])
    status = read(run / "result.json")
    require(receipt["result"] == status["result"] == "passed" and status["id"] == run.name
            and receipt["admissionId"] == status["admissionId"] and receipt["restored"] is True
            and status["restored"] is True and receipt["launchNoticeClosed"] is True
            and status["collectionComplete"] and not status["restoreErrors"], "Unfinished or mismatched run")
    desc = read(manifest)
    require(desc["id"] == extension and desc["version"] == version and edition in desc["editions"],
            "Unexpected test extension manifest")
    fingerprint = digest(manifest)
    module = desc["exports"]["sample"]["providerModule"]["sha256"]
    scenario = run / "scenario.json"
    scenario_hash = digest(scenario)
    previous, nonces, identity = 0, set(), None
    for i, record in enumerate(read(scenario)["steps"]):
        args = record.get("args", {})
        if args.get("extension") != extension:
            continue
        # Select from the signed-off plan only. A wrong actor in a reply must still fail below.
        if select_actor and args["request"]["targetFormId"] != actor:
            continue
        row = read(run / f"step-{i:03d}.json")
        ev, data, header = row["evidence"], row["result"], row["extension"]
        require(ev["runId"] == run.name and ev["scenarioSha256"] == scenario_hash and ev["gameEdition"] == edition
                and ev["step"]["index"] == i and ev["step"]["name"] == record["name"]
                and ev["manifestSha256"] == fingerprint and ev["provider"]["module"]["sha256"] == module
                and header["extension"] == extension and header["version"] == args["version"] == version
                and header["operation"] == args["operation"] == "sample", "Wrong run, step or provider")
        sample, proc, owner = data["sample"], data["process"], data["actor"]
        key = (proc["pid"], proc["createdFileTime100ns"], sample["lifecycleEpoch"], owner["runtimeHandle"], owner["cell"])
        require(identity in (None, key) and proc["identityAvailable"] and key[:2] == (ev["game"]["pid"], ev["game"]["birth"])
                and sample["lifecycleEpoch"] == data["lifecycleEpoch"] and owner["runtimeHandle"]
                and runtime_handle in (None, owner["runtimeHandle"])
                and owner["form"] == args["request"]["targetFormId"] == actor, "Stale actor or game identity")
        require(sample["sequence"] > previous and sample["requestNonce"] and sample["requestNonce"] not in nonces,
                "Replayed observer result")
        nonces.add(sample["requestNonce"])
        identity, previous = key, sample["sequence"]
        require(data["ok"] and data["available"], "Unavailable observer result")
        yield record["name"], args["request"], row


def extension_samples(managed, manifest, extension, version, *, edition="se", actor=20, runtime_handle=None,
                      select_actor=False):
    """Expose just the observed data to callers that do not need the evidence envelope."""
    records = extension_records(managed, manifest, extension, version, edition=edition, actor=actor,
                                runtime_handle=runtime_handle, select_actor=select_actor)
    for label, request, record in records:
        yield label, request, record["result"]


def samples(managed, manifest, *, edition="se", actor=20, runtime_handle=None):
    """Yield individual reads. Never join poses from separate observer callbacks."""
    for label, request, data in extension_samples(managed, manifest, EXTENSION, VERSION, edition=edition,
                                                  actor=actor, runtime_handle=runtime_handle):
        require(data["truncated"] is False, "Incomplete Geometry result")
        g, frame = data["geometry"], data["producerFrame"]
        w = g["window"]
        require(g["perspective"] == "third-person" and w["consistent"] and frame is not None
                and w["frameBefore"] == frame == w["frameAfter"] and w["startNs"] < w["endNs"],
                "Inconsistent pose window")
        yield label, request.get("selection"), frame, g


def matrix(transform):
    result = np.eye(4)
    result[:3, :3] = np.asarray(transform["rotation"]) * transform["scale"]
    result[:3, 3] = transform["translation"]
    require(np.isfinite(result).all() and transform["scale"] > 0, "Invalid pose")
    return result


def verify_mesh(g, ref, *, allow_sparse=False):
    """Check the actual skin slots, rest binds, packed influence set and selected CPU stream."""
    require(g["status"] == "available" and g["matchCount"] == len(g["matches"]) == 1
            and g["skinStatus"] in ("available", "partial") and g["vertexStatus"] == g["topologyStatus"] == "available",
            "Incomplete or ambiguous mesh")
    mesh, signature = g["matches"][0], g["topology"]
    require(mesh["name"].casefold() == ref["name"].casefold() and mesh["skinned"] and not mesh["dynamic"]
            and mesh["vertexCount"] == ref["vertices"] and g["stream"]["indexSpace"] == "runtime_global"
            and mesh["triangleCount"] == signature["triangleCount"] == ref["triangles"]
            and ref["topology"] in (signature["directFNV64"], signature["mappedFNV64"]), "NIF topology mismatch")
    bones = g["bones"]
    require(len(bones) == g["boneCount"] == len(ref["bones"]), "Skin palette size changed")
    missing = {i for i, bone in enumerate(bones) if bone["name"] is None or bone["world"] is None}
    if missing:
        require(allow_sparse and g["skinStatus"] == "partial"
                and sorted(missing) == g["missingBoneNodes"] and g["transformCount"] == len(bones) - len(missing),
                "Unresolved skin slots")
    for i, (bone, name) in enumerate(zip(bones, ref["bones"], strict=True)):
        require(bone["index"] == i, "Changed palette order")
        if i in missing:
            # Some unweighted ear slots have no NIF bind. Every positive
            # influence below still requires its original bind and index.
            require(bone["name"] is bone["world"] is bone["skinToWorldRows"] is None,
                    "Incomplete missing-slot record")
        else:
            require(PREFIX.sub("", bone["name"]).casefold() == name.casefold(),
                    f"Different bone at {i}: {bone['name']} / {name}")
        if name in ref["binds"]:
            require(np.allclose(matrix(bone["skinToBone"]), ref["binds"][name], atol=0.00005, rtol=0),
                    f"Different skin bind at {i}: {name}")
    ids, vertices = ref["indices"], g["vertices"]
    require(ids == [v["index"] for v in vertices] and g["vertexSamples"] == len(ids) == len(set(ids)),
            "Different vertex selection")
    for v, expected in zip(vertices, ref["weights"], strict=True):
        bits = v["halfBits"]
        require(len(bits) == len(v["boneIndices"]) == 4 and all(type(n) is int and 0 <= n <= 65535 for n in bits),
                "Invalid packed influences")
        values = np.asarray(bits, dtype=np.uint16).view(np.float16)
        require(np.isfinite(values).all() and np.all(values >= 0) and np.array_equal(values, v["weights"]),
                "Changed half weights")
        actual = {}
        for slot, weight in zip(v["boneIndices"], values, strict=True):
            if weight:
                require(type(slot) is int and 0 <= slot < len(bones) and slot not in actual
                        and ref["bones"][slot] in ref["binds"],
                        "Unresolved or duplicate weighted slot")
                actual[slot] = float(weight)
        require(actual and actual == {int(i): w for i, w in expected.items()}, f"Skin weights differ at {v['index']}")
        require(np.isfinite(v["cpuPosition"]).all(), "Invalid CPU vertex")
        if missing.isdisjoint(actual):
            require(v["predictedWorld"] is not None and np.isfinite(v["predictedWorld"]).all(), "Unresolved vertex")
        else:
            require(v["predictedWorld"] is None, "Cannot predict a vertex with an unresolved influence")
    return mesh["path"]
