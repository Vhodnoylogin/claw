"""Probe one transformation overhaul at a time, before CLAW in MO2 and plugin order."""
import copy
import json

from qualification_016 import require


MANAGERS = {
    "gr": ("Growl - Werebeasts of Skyrim.esp", 0x014C1A, "HRI_Manager_Quest"),
    "mt": ("Moonlight Tales Mini.esp", 0x005900, "MTSE_Quest_Main"),
}


def papyrus(name, script, function, args, subject=None, checks=None):
    payload = dict(action="call", script=script, function=function, args=args, timeoutMs=6000)
    if subject:
        payload["self"] = dict(form=subject)
    return {"name": name, "tool": "papyrus", "args": payload, "timeout": 15,
            "assert": [dict(path=field, equals=value)
                       for field, value in {"called": True, **(checks or {})}.items()]}


def scenario(base, edition, key):
    spec = copy.deepcopy(base)
    if edition not in ("vr", "se"):
        raise ValueError(edition)
    plugin, local, quest = MANAGERS[key]
    # Pinned test orders only. Assert the resolved identity before calling it.
    form = f"0x{(0x0C if edition == 'vr' else 0x0D):02X}{local:06X}"
    steps = spec["steps"]

    def before(label, additions):
        idx, = [i for i, step in enumerate(steps) if step["name"] == label]
        steps[idx:idx] = additions

    before("cast-vanilla-beast-form-once", [
        papyrus("overhaul quest", "Game", "GetFormFromFile", [local, plugin],
                checks={"returned.editorId": quest, "returned.formId": form}),
        papyrus("overhaul running", "Quest", "IsRunning", [], form),
    ])
    if key == "gr":
        # Growl's first transformation asks whether to become a wolf or a bear.
        # Never accept an arbitrary modal or silently retry a selection.
        dialog = {"messageBoxOpen": True, "bodyText": "Choose a werebeast form.",
                  "buttons.0": "Werewolf", "buttons.1": "Werebear"}
        def menu(name, args, checks, poll=False):
            item = {"name": name, "tool": "menu", "args": args, "timeout": 20,
                    "assert": [dict(path=k, equals=v) for k, v in checks.items()]}
            if poll:
                item["poll"] = True
            return item
        idx, = [i for i, step in enumerate(steps) if step["name"] == "cast-vanilla-beast-form-once"]
        steps[idx+1:idx+1] = [
            menu("Growl opens", {"action": "list"}, {"messageBoxOpen": True}, True),
            menu("Growl question", {"action": "describe"}, dialog),
            menu("Growl confirmation", {"action": "describe"}, dialog),
            menu("Growl werewolf", {"action": "accept", "index": 0}, {"queued": True, "index": 0}),
            menu("Growl closed", {"action": "list"}, {"messageBoxOpen": False}, True),
        ]
    player = {"form": "0x00000014"}
    before("active-vanilla-werewolf-timer", [
        papyrus("overhaul race", "Actor", "GetRace", [], player["form"],
                {"returned.formId": "0x000CDD84"}),
        *(papyrus("overhaul " + read, "CLAWDistributionNative", read, [player])
          for read in ("GetStatus", "GetLastError", "GetAppliedCoatPattern", "GetCoatPatternStatus")),
        papyrus("overhaul in beast form", "Quest", "IsRunning", [], form),
    ])
    steps.append(papyrus("overhaul returned", "Actor", "GetRace", [], player["form"],
                         {"returned.formId": "0x00013746"}))
    spec["name"] = "CLAW 016 " + edition.upper() + " " + quest
    return spec


def manager_case(edition, key):
    label = "rc1" + key
    if edition == "vr":
        from sex_dispatch import scenario as player
        base = player(label, "male")
    else:
        from turn_response import scenario as motion
        base = dict(motion(), name="CLAW 016 SE integrated host and motion " + label)
    return scenario(base, edition, key)


def analyze(folder, edition, key):
    spec = manager_case(edition, key)
    require(json.loads((folder / "scenario.json").read_bytes()) == spec, "Unexpected compatibility scenario")
    steps = {step["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
             for i, step in enumerate(spec["steps"])}

    def read(name):
        return steps["overhaul " + name]["returned"]

    require(read("quest")["editorId"] == MANAGERS[key][2] and read("race")["formId"] == "0x000CDD84"
            and read("returned")["formId"] == "0x00013746", "Unverified identity or race")
    require(read("GetStatus") == 2 and not read("GetLastError"), "Appearance link failed")
    info = dict(manager=read("quest")["editorId"], running=[read("running"), read("in beast form")],
                coat=read("GetAppliedCoatPattern"), raceRestored=True)
    if edition == "vr":
        from sex_dispatch import analyze_scenario
        info["beastScale"] = analyze_scenario(folder, spec, "male")["beastScale"]
    else:
        from turn_response import sample
        captures = [steps[step["name"]]["result"] for step in spec["steps"] if step["tool"] == "test-extension"]
        measured = [sample(data, .65) for data in captures if data["fsmp"]["status"] != "armed"]
        require(len(measured) >= 40 and all(b[0] > a[0] for a, b in zip(measured, measured[1:])),
                "Insufficient FSMP observations")
        info["fsmpObservations"] = len(measured)
    return info
