"""Automatic OBody source tests. Never ask OBody to generate or assign a preset."""
from compatibility_016 import papyrus

CLAW = "CLAWDistributionNative"
HOST = "CLAWOBodySourceHost"


def quest(plugin, name, form):
    return [
        papyrus(name + " resolve", "Game", "GetFormFromFile", [0x800, plugin],
                checks={"returned.editorId": name, "returned.formId": form}),
        papyrus(name + " running", "Quest", "IsRunning", [], form, {"returned": True}),
    ]


def source_status(prefix, host):
    return [
        papyrus(prefix + "GetOBodySourceStatus", CLAW, "GetOBodySourceStatus", []),
        papyrus(prefix + "GetLastResult", HOST, "GetLastResult", [], host),
    ]


def hosts(edition):
    if edition == "se":
        from turn_response import scenario
        spec = scenario()
        spec["name"] += "ob"
        spec["steps"][6:6] = quest("CLAW.esp", HOST + "Quest", "0xFE009800")
        return spec
    if edition != "vr":
        raise ValueError(edition)
    from sex_dispatch import scenario
    spec = scenario("rc1ng", "female")
    host = "0xFE001800"
    spec["steps"][12:12] = (quest("CLAW.esp", HOST + "Quest", host)
                            + quest("CLAW - VR Body.esp", "CLAWPhysicsHostQuest", "0x0D000800")
                            + source_status("initial ", host))
    spec["steps"].extend(source_status("final ", host))
    return spec


def vr_reload():
    """Probe readiness after an owned reload, then introduce an ordinary female NPC."""
    spec = hosts("vr")
    steps = spec["steps"] = spec["steps"][:20]
    spec["name"] = "OBody NG availability after loading VR save"
    host = "0xFE001800"
    for operation in ("save_game", "load_game"):
        check = ({"save.completed": True, "save.ownedByAttempt": True, "save.cell.editorId": spec["cell"]}
                 if operation == "save_game" else
                 {"lifecycle.worldReady": True, "lifecycle.pidChanged": False, "lifecycle.generationChanged": True,
                  "lifecycle.oldReferenceTagsInvalidated": True, "lifecycle.destinationCell.editorId": spec["cell"]})
        steps.append({"name": operation, "tool": "platform", "timeout": 120,
                      "args": dict(operation="input.perform", request=dict(
                          action=operation, scope="owned-disposable-profile", saveTag="claw-source")),
                      "assert": [dict(path=k, equals=v) for k, v in check.items()]})
    steps.extend(dict(item, name="post-load " + item["name"]) for item in quest("CLAW.esp", HOST + "Quest", host))
    steps.extend(source_status("reload ", host))
    steps.append(papyrus("base form", "Game", "GetFormFromFile", [0x13BAB, "Skyrim.esm"],
                         checks={"returned.formId": "0x00013BAB"}))
    steps.append(papyrus("ordinary actor", "ObjectReference", "PlaceAtMe",
                         [{"form": "0x00013BAB"}, 1, False, False], "0x00000014"))
    for index, day in enumerate((.3525, .354, .356, .358)):
        steps.append({"name": "load wait " + str(index), "tool": "inspect", "args": {"kind": "scene"},
                      "assert": [{"path": "playerLoaded", "equals": True},
                                 {"path": "cell.editorId", "equals": spec["cell"]},
                                 {"path": "daysPassed", "min": day}],
                      "guardWorld": True, "timeout": 38, "poll": True})
        steps.extend(source_status(f"ordinary {index} ", host))
    return spec


def readiness(values):
    status = [values[k + "GetOBodySourceStatus"]["returned"]
              for k in ["initial ", "reload ", *(f"ordinary {i} " for i in range(4))]]
    reload = values["load_game"]["lifecycle"]
    actor = values["ordinary actor"]["returned"]
    if not (status == [1, 2, 4, 4, 4, 4] and reload["worldReady"] and reload["generationChanged"]
            and not reload["pidChanged"] and actor["formType"] == "62" and actor["formId"].startswith("0xFF")
            and values["post-load CLAWOBodySourceHostQuest running"]["returned"]):
        raise ValueError("Expected a new stock generation after an owned reload")
    return dict(providerStatus=status, stockBase=values["base form"]["returned"]["formId"],
                actor=actor["formId"], sourceEnabled=True, wildAssignmentObserved=False)


def wild_case():
    spec = hosts("se")
    spec["name"] = "Automatic OBody NG wild actor source"
    steps = spec["steps"] = spec["steps"][:8]
    actors = {"first": "0x0D000900", "second": "0x0D000901", "wolf": "0x0E000901"}
    wolf = {"form": actors["wolf"]}

    def read(*args, **kwargs):
        steps.append(dict(papyrus(*args, **kwargs), timeout=20))

    for label, form in actors.items():
        plugin = "test_CLAW_CreatureMotion.esp" if label == "wolf" else "test_CLAWExternalCoats.esp"
        read(label + " identity", "Game", "GetFormFromFile", [int(form[-3:], 16), plugin],
             checks={"returned.formId": form})
        read(label + " 3D", "Actor", "Is3DLoaded", [], form, {"returned": True})
    read("wolf race", "Actor", "GetRace", [], actors["wolf"], {"returned.formId": "0x000CDD84"})
    for i in range(7):
        prefix = f"{i} "
        read(prefix + "enabled", CLAW, "GetOBodySourceStatus", [])
        read(prefix + "feedback", HOST, "GetLastResult", [], "0xFE009800")
        for label, form in actors.items():
            read(prefix + label, "OBodyNative", "GetPresetAssignedToActor", [{"form": form}])
        for label, fn in [("status", "GetStatus"), ("family", "GetMorphFamily"), ("error", "GetLastError")]:
            read(prefix + label, CLAW, fn, [wolf])
        read(prefix + "torso", CLAW, "GetOwnMorph", [wolf, "CLAWTorsoGirth"])
        read(prefix + "applied", "NiOverride", "GetBodyMorph", [wolf, "CLAWTorsoGirth", "CLAW.Distribution"])
    return spec


def wild_after_load():
    """Let OBody populate a new stock human after load, without requesting a wolf preset."""
    spec = wild_case()
    spec["name"] += " after provider ready"
    steps = spec["steps"]
    player = "0x00000014"
    i, = [i for i, v in enumerate(steps) if v["name"] == "0 enabled"]
    steps[i:i] = [
        papyrus("loaded generation", CLAW, "GetOBodySourceStatus", []),
        papyrus("loaded assignment", "OBodyNative", "GetPresetAssignedToActor", [{"form": "0x0E000901"}]),
        papyrus("ordinary base", "Game", "GetFormFromFile", [0x13BAB, "Skyrim.esm"],
                checks={"returned.formId": "0x00013BAB"}),
        papyrus("ordinary actor", "ObjectReference", "PlaceAtMe",
                [{"form": "0x00013BAB"}, 1, False, False], player, {"returned.formType": "62"}),
        papyrus("normal view", "Game", "ForceFirstPerson", []),
        papyrus("turn away from fixtures", "ObjectReference", "SetAngle", [0., 0., 270.], player),
    ]
    steps.extend([
        papyrus("clear sightline", "ObjectReference", "SetAngle", [-45., 0., 148.], player),
        papyrus("actual yaw", "ObjectReference", "GetAngleZ", [], player),
        papyrus("actual pitch", "ObjectReference", "GetAngleX", [], player),
        papyrus("empty reticle", "Game", "GetCurrentCrosshairRef", [], checks={"returned": None}),
        papyrus("empty reticle again", "Game", "GetCurrentCrosshairRef", [], checks={"returned": None}),
    ])
    return spec


def assignment(values):
    """Separate the provider's actual assignment from the request and its readiness signal."""
    def read(name):
        return values[name]["returned"]

    assigned = [read(f"{i} wolf") for i in range(7)]
    torso = [read(f"{i} torso") for i in range(7)]
    first = next((i for i, preset in enumerate(assigned) if preset), None)
    if not (read("wolf race")["formId"] == "0x000CDD84" and read("wolf 3D")
            and not read("loaded assignment") and first is not None
            and len(set(assigned[first:])) == 1 and all(read(f"{i} enabled") == 4
                and read(f"{i} status") == 2 and read(f"{i} family") == "CLAW.HIMBO.5.8.Geometry1"
                and not read(f"{i} error") and read(f"{i} applied") == value
                for i, value in enumerate(torso))
            and read("empty reticle") is None and read("empty reticle again") is None):
        raise ValueError("Unconfirmed wild source assignment or reticle")
    return dict(actor=read("wolf identity")["formId"], preset=assigned[first],
                initialStatus=read("loaded generation"), firstNonemptyIndex=first,
                torso=torso, matchingRaceMenuReads=len(torso), finalStatus=read("6 enabled"),
                finalYaw=round(read("actual yaw"), 3), finalPitch=read("actual pitch"),
                emptyReticleReads=2)
