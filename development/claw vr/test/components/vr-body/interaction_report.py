"""Read compact HIGGS and CBPC outcomes from a completed virtual session."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "contacts"))
from interaction_scene import scenario
from reach_scene import verify_tracking


def analyze(folder, mode):
    def get(file):
        return json.loads((folder / file).read_bytes())
    spec = scenario(mode)
    state = get("state.json")
    if (get("scenario.json") != spec or state["result"] != "passed" or not state["restored"]
            or state["restoreErrors"] or state["saveCustody"]["status"] != "unchanged"
            or state["gameTermination"]["kind"] != "normal_close" or state["gameTermination"]["exitCode"] != 0):
        raise ValueError("Run not qualified")
    samples, motions, reads = [], {}, {}
    for i, step in enumerate(spec["steps"]):
        label, args = step["name"], step["args"]
        row = get(f"step-{i:03}.json")
        if args.get("extension") == "autotest.cbpc":
            samples.append((label, args["request"], row["result"]))
        if label.endswith(" move"):
            frame = args["frame"]
        if label.startswith(("tracked ", "0 tracked ", "1 tracked ")):
            verify_tracking(frame, row["frame"])
        if args.get("kind") == "world_observer" and label[0].isdigit():
            rig = row["vrPicking"]["nodes"]
            motions[label.rsplit(" ", 1)[0]] = rig["rightWand"]["world"]["translation"]
        if args.get("script") in ("HiggsVR", "CLAWReachFixture"):
            reads[label] = row["returned"]
    result = dict(run=folder.name, steps=len(spec["steps"]), wand=motions)
    if mode in ("cbpc", "reactivate"):
        from probe_windows import held_batches
        labels = [f"hold {i}" for i in range(5)]
        if mode == "reactivate":
            labels = [f"{cycle} {label}" for cycle in range(2) for label in labels]
        hits = []
        checkpoints = [step["name"] for step in spec["steps"] if step["name"].startswith("checkpoint ")]
        for label, total, events in held_batches(samples, labels, 1_000_000_000, checkpoints=checkpoints):
            nodes = [e["stringArg"] for e in events]
            hits.append(dict(label=label, fresh=total, held=nodes, chest=nodes.count("CLAWContactChestReceiver")))
        result["holds"] = hits
        result["chestControlPassed"] = all((h["chest"] > 0) == (i % 5 in (1, 3))
                                             for i, h in enumerate(hits))
        result["windowSequences"] = [v["cbpc"]["sequence"] for _, _, v in samples]
        if checkpoints:
            result["checkpoints"] = {label: row["cbpc"]["sequence"]
                                     for label, _, row in samples if label in checkpoints}
    else:
        target = reads["place"]["formId"]
        for i in range(9):
            coords = reads[f"npc {i}"]
            if len(coords) != 13 or (int(coords[0]) & 0xffffffff) != int(target, 16):
                raise ValueError("Wrong NPC")
            held = reads[f"held {i}"]
            node = reads[f"node {i}"]
            if i in (4, 5, 6):
                if held["formId"] != target or node != "NPC Head [Head]":
                    raise ValueError("Grip did not hold the intended head")
            elif held is not None or node:
                raise ValueError("Unexpected grip outside the hold")
        result["observations"] = reads
        result["heldDeltaY"] = dict(head=reads["npc 6"][5] - reads["npc 5"][5],
                                     pelvis=reads["npc 6"][11] - reads["npc 5"][11],
                                     wand=motions["6"][1] - motions["5"][1])
    return result


if __name__ == "__main__":
    print(json.dumps(analyze(Path(sys.argv[1]), sys.argv[2]), indent=2))
