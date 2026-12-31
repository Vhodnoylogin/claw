"""Inspect automatic coat textures on the third-person model across an owned save."""
from copy import deepcopy
import json

from compatibility_016 import papyrus
from qualification_016 import normalize, require

PLAYER = {"form": "0x00000014"}
SCRIPT = "CLAWDistributionNative"


def audit(label):
    for call in ("GetStatus", "GetAppliedCoatPattern", "GetCoatPatternStatus",
                 "RequestCoatSurfaceAudit", "GetCoatSurfaceAuditChunks"):
        checks = {"GetStatus": {"returned": 2}, "RequestCoatSurfaceAudit": {"returned": True}}
        step = papyrus(label + " " + call, SCRIPT, call, [PLAYER], checks=checks.get(call))
        if call == "GetCoatSurfaceAuditChunks":
            step["assert"].append({"path": "returned.0", "exists": True})
            step.update(poll=True, guardWorld=True, timeout=4)
        yield step


def male_motion(steps):
    """Use the original male Nord, an Auburn colour record and HIMBO inputs."""
    actor = "0x00000007"
    auburn = "0x000A0431"
    steps[6:8] = [
        papyrus("male", "ActorBase", "GetSex", [], actor, {"returned": 0}),
        papyrus("apply auburn", "ActorBase", "SetHairColor", [{"form": auburn}], actor),
        papyrus("refresh hair", "Game", "UpdateHairColor", []),
        papyrus("auburn", "ActorBase", "GetHairColor", [], actor, {"returned.formId": auburn}),
    ]
    for row in steps:
        args = row["args"]
        if args.get("function") == "ConfigureMorphFamily":
            args["args"][1] = "CLAW.HIMBO.5.8.Geometry1"
        elif args.get("function") in ("SetBodyMorph", "GetBodyMorph"):
            key = args["args"][1]
            args["args"][1] = {"Breasts": "BellyRounder", "BigBelly": "BellyPot"}[key]
            row["name"] = row["name"].replace(key, args["args"][1])
        for test in row["assert"]:
            if test["path"] == "refs.0.actor.sex":
                test["equals"] = 0
        row["name"] = row["name"].replace("3ba-wolf", "himbo-wolf")


def scenario(edition, male=False, settled=False):
    if edition == "vr":
        require(not male and not settled, "SE-only motion fixture")
        from view_cycles import scenario as view
        spec = view("wolf")
        for label in ("before", "after"):
            index, = [i for i, row in enumerate(spec["steps"])
                      if row["name"] == label + " inventory"]
            spec["steps"][index + 1:index + 1] = list(audit("material " + label))
        return dict(spec, name="CLAW VR coat reload")
    if edition != "se":
        raise ValueError(edition)
    from turn_response import scenario as turns
    spec = turns()
    steps = spec["steps"]
    end = "after turn 3 sample 9" if male or settled else "held 3"
    boundary, = [i for i, step in enumerate(steps) if step["name"] == end]
    out = steps[:boundary + 1]
    out.extend(audit("material before"))
    for action, checks in (
        ("save_game", {"save.completed": True, "save.ownedByAttempt": True,
                       "save.cell.editorId": spec["cell"]}),
        ("load_game", {"lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                       "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True,
                       "lifecycle.destinationCell.editorId": spec["cell"]}),
    ):
        out.append({"name": action, "tool": "platform", "timeout": 120,
                    "args": {"operation": "input.perform", "request": {
                        "action": action, "scope": "owned-disposable-profile", "saveTag": "claw-coat"}},
                    "assert": [{"path": k, "equals": v} for k, v in checks.items()]})
    for row in deepcopy(steps[18:21] + steps[23:27]):
        out.append(dict(row, name="reloaded " + row["name"]))
    out.extend(audit("material after"))
    out.extend(steps[-6:])
    if male:
        male_motion(out)
    suffix = " HIMBO" if male else (" settled" if settled else "")
    return dict(spec, name="CLAW SE coat reload" + suffix, steps=out)


def steps_by_name(folder, spec):
    require(json.loads((folder / "scenario.json").read_bytes()) == spec, "Different coat scenario")
    return {s["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
            for i, s in enumerate(spec["steps"])}


TEXTURES = {
    "body": "body", "head": "head", "body_clawchest": "head",
    "scalpfurblend": "furback", "chestblend": "furback", "furfaceblend": "furface",
    "fur_face": "furface", "fur_tailtip": "furtail", "fur_shoulders": "furshoulders",
    "fur_chest": "furchest", "fur_belly": "furbelly", "fur_back": "furback", "fur_arms": "furarms",
}


def verify_material(data, phase, pins, *, fallback, auburn, early=False):
    label = f"material {phase} "

    def read(call):
        return data[label + call]["returned"]

    pattern = read("GetAppliedCoatPattern")
    status = read("GetCoatPatternStatus")
    require(read("GetStatus") == 2 and read("RequestCoatSurfaceAudit") is True, "Inactive body")
    a = json.loads("".join(read("GetCoatSurfaceAuditChunks")))
    require(a["schema"] == 1 and a["leaseRootCurrent"] and 0 <= a["ageMs"] < 2000, "Stale audit")
    active = [x for x in a["surfaces"] if x["managed"]]
    require(len(active) == len(TEXTURES) and {x["name"].casefold() for x in active} == TEXTURES.keys(),
            "Missing or duplicate surface")
    decision = a.get("coatDecision")
    if fallback:
        require(not pattern and not decision and "coat unavailable: DDS missing" in status, "No fallback")
    else:
        require(pattern == "elegant-2k-2.1/timber" and "applied private coat" in status, "Wrong body coat")
        if not early:
            require(decision and decision["pattern"] == pattern and 0 <= decision["variation"] <= 1,
                    "Incomplete coat decision")
    bound = {}
    for row in active:
        key = row["name"].casefold()
        palette = "valleybrown" if auburn and key != "body" else "timber"
        prefix = ("textures/actors/character/werewolf/elegant/player" if fallback
                  else "textures/diverseelegantwerewolves/" + palette + "/")
        path = prefix + TEXTURES[key] + ".dds"
        require(path == normalize(row["diffusePath"]) == normalize(row["diffuseResource"])
                and pins[path]["status"] == "verified", "Wrong resource for " + key)
        require(all(row[x] is (not fallback) for x in
                    ("tracked", "ownProperty", "ownMaterial", "ownGuard", "ownTextureSet", "ownDiffuse")),
                "Unexpected material owner for " + key)
        if not early:
            require(row["healthyLease"] is (not fallback), "Unsettled material for " + key)
        bound[key] = path
    return dict(sample=int(a["sample"]), generation=int(a["modelGeneration"]), ageMs=a["ageMs"],
                privateSurfaces=sum(r["healthyLease"] for r in active), resources=bound,
                pattern=pattern, variation=decision["variation"] if decision else None)


def analyze(folder, spec, pins, *, fallback=False, auburn=False, early=False):
    data = steps_by_name(folder, spec)
    if auburn:
        require(data["auburn"]["returned"]["formId"] == "0x000A0431", "Different hair")
    saved, loaded = data["save_game"]["save"], data["load_game"]["lifecycle"]
    require(saved["completed"] and saved["ownedByAttempt"] and loaded["worldReady"]
            and loaded["generationChanged"] and not loaded["pidChanged"]
            and loaded["oldReferenceTagsInvalidated"], "Unverified reload")
    args = dict(fallback=fallback, auburn=auburn)
    a = verify_material(data, "before", pins, early=early, **args)
    b = verify_material(data, "after", pins, **args)
    require(b["generation"] > a["generation"] and b["sample"] > a["sample"], "Reused audit")
    require(a["resources"] == b["resources"] and a["pattern"] == b["pattern"], "Coat changed")
    if not early:
        require(a["variation"] == b["variation"], "Variation changed")
    library = [row["status"] for key, row in pins.items() if key.startswith("textures/diverseelegantwerewolves/")]
    require(library == ["not-found" if fallback else "verified"] * 90, "Incomplete library coverage")
    return dict(generations=[a["generation"], b["generation"]], surfaces=len(b["resources"]),
                privateSurfaces=[a["privateSurfaces"], b["privateSurfaces"]],
                body=b["resources"]["body"], head=b["resources"]["head"],
                variation=[a["variation"], b["variation"]], fallback=fallback,
                save={k: saved[k] for k in ("essSha256", "skseSha256")})
