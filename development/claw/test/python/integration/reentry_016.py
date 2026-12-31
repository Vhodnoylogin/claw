"""Verify a two-NEW receipt from the CLAW VR test driver, then compare live materials."""
import json
from pathlib import Path
from qualification_016 import require
from view_coat_016 import audit_materials, material_scenario, height_016


def verify_worlds(state):
    record = state["clawReentry"]
    first = record["closedWorld"]
    game = record["game"]
    require(game["pid"] > 0 and game["birth"] > 0 and state["game"] == game, "Process changed")
    require(record["returnOnce"]["answer"]["called"] and record["crosshairRelease"]["released"]
            and record["secondWorldVerified"], "Missing main-menu handoff")
    markers = []
    for generation, world in enumerate((first, state), 1):
        transition = world["initialWorldTransition"]
        proof = world["newGameStarted"]
        require(transition["completed"] and transition["worldGeneration"] == generation
                and transition["beforeGame"] == transition["afterGame"] == game
                and world["gameplayBootstrap"]["completed"] and transition["mode"] == "new-game"
                and proof["consoleBootstrap"] is False and proof["saveLoaded"] is False
                and proof["events"] and all(e in transition["events"] for e in proof["events"]),
                "Invalid New Game evidence")
        markers.append([transition["cursorBefore"], transition["cursor"]])
    require(markers[0][0] < markers[0][1] <= record["mainMenuCursor"] <= markers[1][0] < markers[1][1],
            "Overlapping worlds")
    return dict(pid=game["pid"], birth=game["birth"], cursors=markers)


def verify(folder):
    state = json.loads((folder / "state.json").read_bytes())
    worlds = verify_worlds(state)
    termination = state["gameTermination"]
    require(state["restored"] and termination["exitCode"] == 0 and termination["identityVerified"]
            and not termination["forcedGameStop"], "Incomplete recovery or unexpected exit")
    require(state["clawReentry"]["closedWorld"]["initialWorldTransition"]["worldInvalidated"]
            and not state["initialWorldTransition"].get("worldInvalidated"), "Wrong active world")
    audit = audit_materials(folder)
    require(audit["humanRestored"] and not audit["changedOnRepeat"], "Colour or return mismatch")
    samples = []
    for i, step in enumerate(material_scenario()["steps"]):
        if step["name"].startswith("wolf 0") and step["name"].endswith(" inventory"):
            result = json.loads((folder / f"step-{i:03}.json").read_bytes())["result"]
            rows = result["geometry"]["matches"]
            require(not result["truncated"] and result["actor"]["form"] == 20
                    and len(rows) == result["geometry"]["matchCount"], "Invalid player sample")
            sample = dict(frame=result["producerFrame"], shapes=len(rows))
            try:
                height_016.bust.sex_dispatch.inventory(rows, "female")
            except ValueError as error:
                sample["failure"] = str(error)
            samples.append(sample)
    require(len(samples) == 5 and all(a["frame"] < b["frame"] for a, b in zip(samples, samples[1:])),
            "Invalid transformation timeline")
    return dict(worlds=worlds, materials=audit, transitionSamples=samples)


if __name__ == "__main__":
    import sys
    print(json.dumps(verify(Path(sys.argv[1])), indent=2))
