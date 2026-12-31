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
