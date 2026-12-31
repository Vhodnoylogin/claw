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


def appearance_case(edition, disable):
    """Isolate the Moonlight setting in a disposable world. This is not a UI test."""
    spec = manager_case(edition, "mt")
    spec["name"] += " appearance " + ("off" if disable else "stock")
    steps = spec["steps"]
    i, = [i for i, step in enumerate(steps) if step["name"] == "overhaul quest"]
    prefix = "0x0C" if edition == "vr" else "0x0D"
    setting, skin = prefix + "02E197", prefix + "02E18A"
    body = "MTSE_Global_Appearance"
    plugin = MANAGERS["mt"][0]
    setup = [
        papyrus("resolve appearance", "Game", "GetFormFromFile", [0x2E197, plugin],
                checks={"returned.formId": setting, "returned.editorId": body}),
        papyrus("resolve armor", "Game", "GetFormFromFile", [0x2E18A, plugin],
                checks={"returned.formId": skin, "returned.scriptType": "Armor"}),
        papyrus("appearance before", "GlobalVariable", "GetValue", [], setting, {"returned": 16.}),
    ]
    if disable:
        setup.append(papyrus("disable MT appearance", "GlobalVariable", "SetValue", [0.], setting))
    setup.append(papyrus("appearance after", "GlobalVariable", "GetValue",
                         [], setting, {"returned": 0. if disable else 16.}))
    steps[i:i] = setup
    j, = [i for i, step in enumerate(steps) if step["name"] == "active-vanilla-werewolf-timer"]
    steps[j:j] = [
        papyrus("stock MT skin worn", "Actor", "IsEquipped", [{"form": skin}], "0x00000014"),
        papyrus("appearance during", "GlobalVariable", "GetValue", [], setting),
    ]
    return spec


def default_moonlight_se():
    """Observe the overhaul's default armor before asking for any CLAW physics data."""
    spec = appearance_case("se", False)
    steps = spec["steps"]
    index = {step["name"]: i for i, step in enumerate(steps)}
    # A missing body is an outcome here. A normal physics run still requires status 2.
    probes = [steps[index["use-third-person-world-route"]]]
    for i in range(6):
        for label in ("overhaul race", "stock MT skin worn", "overhaul GetStatus", "overhaul GetLastError"):
            probes.append(dict(steps[index[label]], name=f"{i} {label}"))
    probes.append(steps[index["turn 0"]])
    steps[index["body"]:index["overhaul race"]] = probes
    return spec


def default_observations(folder):
    spec = default_moonlight_se()
    require(json.loads((folder / "scenario.json").read_bytes()) == spec, "Wrong stock Moonlight scenario")
    rows = {step["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes()).get("returned")
            for i, step in enumerate(spec["steps"])}
    require(rows["overhaul running"] and rows["overhaul in beast form"] and
            rows["overhaul returned"]["formId"] == "0x00013746" and rows["appearance during"] == 16
            and all(rows[f"{i} overhaul race"]["formId"] == "0x000CDD84" for i in range(6)), "Wrong condition")
    return dict(appearance=rows["appearance during"], raceRestored=True,
                skin16Worn=[rows[f"{i} stock MT skin worn"] for i in range(6)],
                status=[rows[f"{i} overhaul GetStatus"] for i in range(6)],
                finalStatus=rows["overhaul GetStatus"], finalError=rows["overhaul GetLastError"])


def unavailable_vr(folder):
    """Record a negative compatibility result even when the quest returned normally."""
    from sex_dispatch import OBSERVATIONS, SETTINGS
    spec = manager_case("vr", "mt")
    require(json.loads((folder / "scenario.json").read_bytes()) == spec, "Wrong default case")
    values = {step["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
              for i, step in enumerate(spec["steps"])}

    def read(key):
        return values[key]["returned"]

    require(read("overhaul running") and read("overhaul in beast form")
            and read("overhaul race")["formId"] == "0x000CDD84"
            and read("overhaul returned")["formId"] == "0x00013746", "Overhaul or race")
    require(all(read("human initial " + key) == read("human return " + key)
                for key in SETTINGS), "Human calibration changed")
    frames = []
    for day in OBSERVATIONS:
        label = f"wolf {day} "
        result = values[label + "inventory"]["result"]
        actor = values[label + "identity"]["actor"]
        geometry = result["geometry"]
        require(result["actor"]["form"] == 20 and actor["race"] == "0x000CDD84" and actor["loaded3D"]
                and not result["truncated"] and geometry["matchCount"] == 0 and not geometry["matches"]
                and read(label + "status") == 4 and read(label + "rig") == read("human initial bodySize"),
                "The missing target signature differs")
        frames.append(result["producerFrame"])
    require(len(set(frames)) == len(frames) and frames == sorted(frames), "Stale snapshots")
    return dict(compatible=False, manager=read("overhaul quest")["editorId"], raceRestored=True,
                frames=frames, geometryMatches=0, status=read("overhaul GetStatus"),
                reason=read("overhaul GetLastError"), humanRestored=True)


def analyze(folder, edition, key, disable=None):
    require(disable is None or key == "mt", "Appearance setting only belongs to Moonlight")
    spec = manager_case(edition, key) if disable is None else appearance_case(edition, disable)
    require(json.loads((folder / "scenario.json").read_bytes()) == spec, "Unexpected compatibility scenario")
    steps = {step["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
             for i, step in enumerate(spec["steps"])}

    def read(name):
        return steps["overhaul " + name]["returned"]

    require(read("quest")["editorId"] == MANAGERS[key][2] and read("race")["formId"] == "0x000CDD84"
            and read("returned")["formId"] == "0x00013746", "Unverified identity or race")
    require(read("running") and read("in beast form"), "Transformation manager was not running")
    require(read("GetStatus") == 2 and not read("GetLastError")
            and read("GetAppliedCoatPattern"), "Appearance link failed")
    info = dict(manager=read("quest")["editorId"], running=[read("running"), read("in beast form")],
                coat=read("GetAppliedCoatPattern"), raceRestored=True)
    if disable is not None:
        info["appearance"] = [steps["appearance " + stage]["returned"] for stage in ("before", "after", "during")]
        info["skin16Worn"] = steps["stock MT skin worn"]["returned"]
        wanted = 0 if disable else 16
        require(info["appearance"] == [16, wanted, wanted] and info["skin16Worn"] is (not disable),
                "Moonlight assignment differs from requested condition")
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
