"""Regression scenarios for the VR view across transformations and owned reloads."""
import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reach_scene import scenario as reach


def scenario(mode):
    spec = reach()
    rows = spec["steps"]
    assert (rows[75]["name"], rows[84]["name"], rows[149]["name"]) == (
        "cast-vanilla-beast-form-once", "inventory", "human return")
    out = rows[:16]

    def add(label, items):
        for item in deepcopy(items):
            item["name"] = f"{label} {item['name']}"
            out.append(item)

    def sample(label):
        add(label, rows[76:77] + rows[78:85] if wolf else rows[2:9] + rows[84:85])
        if wolf:
            for cmd in ("GetAppliedCoatPattern", "GetCoatPatternStatus", "GetHumanWeight", "GetBeastWeight"):
                item = deepcopy(rows[76])
                del item["guardWorld"], item["poll"]
                item["name"] = item["args"]["function"] = cmd
                item["assert"] = item["assert"][:1]
                add(label, [item])
        add(label, rows[85:91] if wolf else rows[12:18])

    if mode == "repeat":
        for cycle in range(2):
            add(cycle, rows[72:92] + rows[145:161])
            # The second cast starts later in the same world. A shared threshold
            # can already be in the past while the quest is still starting.
            if cycle:
                settle = next(r for r in out if r["name"] == "1 wolf settled")
                settle["assert"][-1]["min"] = .364
            timer = deepcopy(rows[145])
            timer.update(name="timer ended", timeout=20)
            timer["assert"][-1]["equals"] = False
            add(cycle, rows[161:171] + rows[2:9] + [timer])
        spec["name"] = "CLAW repeat"
    elif mode in ("human", "wolf"):
        wolf = mode == "wolf"
        if wolf:
            add("cast", rows[72:78])
        sample("before")
        for action, checks in [
            ("save_game", {"save.completed": True, "save.ownedByAttempt": True,
                           "save.cell.editorId": "RealmLorkhan"}),
            ("load_game", {"lifecycle.worldReady": True, "lifecycle.pidChanged": False,
                           "lifecycle.generationChanged": True, "lifecycle.oldReferenceTagsInvalidated": True,
                           "lifecycle.destinationCell.editorId": "RealmLorkhan"}),
        ]:
            out.append({"name": action, "tool": "platform", "timeout": 120,
                        "args": {"operation": "input.perform", "request": {
                            "action": action, "scope": "owned-disposable-profile", "saveTag": "claw-nord"}},
                        "assert": [{"path": k, "equals": v} for k, v in checks.items()]})
        sample("after")
        if wolf:
            add("return", rows[145:161])
        spec["name"] = "CLAW reload " + mode
    else:
        raise ValueError(mode)
    return dict(spec, steps=out)


if __name__ == "__main__":
    print(json.dumps(scenario(sys.argv[1]), indent=2))

def analyze(folder, mode):
    return analyze_scenario(folder, mode, scenario(mode))


def analyze_scenario(folder, mode, spec):
    """Allow a host scenario to interleave additional read-only probes."""
    from reach_scene import heights, SETTINGS, verify_tracking
    from statistics import median
    def read(name):
        return json.loads((folder / name).read_bytes())
    state = read("state.json")
    if (read("scenario.json") != spec or state["result"] != "passed" or
            state["gameTermination"]["kind"] != "normal_close" or state["gameTermination"]["exitCode"] != 0 or
            state["saveCustody"]["status"] != "unchanged" or not state["restored"] or state["restoreErrors"]):
        raise ValueError("Scenario, termination or restoration mismatch")
    settings, geometry, coat, poses, witnesses = {}, {}, {}, {}, {}
    for i, step in enumerate(spec["steps"]):
        name = step["name"]
        row = read(f"step-{i:03}.json")
        if step["args"].get("function") == "VrikGetSetting":
            group, key = name.rsplit(" ", 1)
            settings.setdefault(group, {})[key] = row["returned"]
        if name.endswith("inventory") and step["args"].get("extension") == "autotest.geometry":
            shapes = row["result"]["geometry"]["matches"]
            geometry[name] = sorted([x["name"], x["vertexCount"], x["triangleCount"]]
                                    for x in shapes if x["skinned"] and x["vertexCount"])
        if name.startswith(("before ", "after ")) and name.endswith((
                "GetAppliedCoatPattern", "GetCoatPatternStatus", "GetBeastWeight", "GetHumanWeight")):
            group, key = name.split()
            coat.setdefault(group, {})[key] = row["returned"]
        if step["tool"] == "driver":
            frame = step["args"]["frame"]
        if name.endswith(" begin"):
            verify_tracking(frame, row["frame"])
        if " sample " in name and name.split()[0] in ("0", "1", "before", "after"):
            group = name.split(" sample ")[0]
            sample = heights(row, "wolf" in name)
            poses.setdefault(group, []).append(sample)
        if name == "save_game":
            witnesses.update({k:row["save"][k] for k in ("essSha256", "skseSha256")})
        if name == "load_game":
            witnesses.update({k:row["lifecycle"][k] for k in ("worldReady", "pidChanged", "generationChanged")})
    initial = settings["human initial"]
    for group, values in settings.items():
        if set(values) != set(SETTINGS):
            raise ValueError("Partial calibration")
        if "wolf" not in group and values != initial:
            raise ValueError("Human calibration changed")
    if len(geometry) != 2 or not all(geometry.values()):
        raise ValueError("Missing geometry")
    a, b = geometry.values()
    if mode == "repeat":
        if settings["0 wolf"] != settings["1 wolf"]:
            raise ValueError("Second calibration changed")
    elif mode == "wolf":
        if settings["before wolf"] != settings["after wolf"] or coat["before"] != coat["after"]:
            raise ValueError("Reload changed calibration or coat")
    medians = {g:{k:round(median(p[k] for p in samples[-3:]), 3) for k in samples[0]} for g,samples in poses.items()}
    return dict(run=folder.name, mode=mode, steps=len(spec["steps"]), settings=settings, coat=coat,
                poses=medians, checkpoint=witnesses, matchingInventory=a==b, inventory=geometry)
