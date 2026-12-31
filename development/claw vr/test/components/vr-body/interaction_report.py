"""Read compact HIGGS and CBPC outcomes from a completed virtual session."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "contacts"))
from interaction_scene import scenario
from reach_scene import verify_tracking


def player_windows(samples, game):
    """Only the three observed form changes can start a new provider window."""
    from probe_windows import callback_batches
    starts = ("0 arm", "checkpoint 0 human return", "checkpoint 1 wolf", "checkpoint 1 human return")
    windows = []
    if not samples:
        raise ValueError("Missing samples")
    frame = end = -1
    first = samples[0][2]
    for row in samples:
        label, request, data = row
        actor, proc, cb = data["actor"], data["process"], data["cbpc"]
        if (not proc["identityAvailable"] or proc["pid"] != game["pid"]
                or proc["createdFileTime100ns"] != game["birth"] or actor != first["actor"]
                or actor["form"] != 20 or not actor["runtimeHandle"] or request["targetFormId"] != 20
                or data["lifecycleEpoch"] != first["lifecycleEpoch"]
                or data["sample"]["lifecycleEpoch"] != data["lifecycleEpoch"]
                or data["producerFrame"] <= frame or cb["windowEndNs"] <= end):
            raise ValueError("Changed player, process, world or observation order")
        if label in starts:
            if (len(windows) >= len(starts) or starts[len(windows)] != label
                    or cb["windowStartNs"] <= end or cb["windowStartNs"] != cb["windowEndNs"]
                    or cb["status"] != "armed" or cb["sequence"] != 0):
                raise ValueError("Expected a fresh arm on form change")
            windows.append([])
        if not windows:
            raise ValueError("Missing first player arm")
        windows[-1].append(row)
        frame, end = data["producerFrame"], cb["windowEndNs"]
    if len(windows) != len(starts):
        raise ValueError("Missing form change")
    for rows in windows[1::2]:
        if (len(rows) < 2 or rows[-1][2]["cbpc"]["windowEndNs"] -
                rows[0][2]["cbpc"]["windowStartNs"] < 1_000_000_000):
            raise ValueError("Missing human control")
        for _, fresh in callback_batches(rows):
            if any(e["stringArg"].startswith("CLAWContact") for e in fresh):
                raise ValueError("Wolf contact in human form")
    return windows


def analyze(folder, mode, observer_version="1.1.2"):
    def get(file):
        return json.loads((folder / file).read_bytes())
    spec = scenario(mode, observer_version)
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
        hits = []
        checkpoints = [step["name"] for step in spec["steps"] if step["name"].startswith("checkpoint ")]
        windows = player_windows(samples, state["game"]) if mode == "reactivate" else [samples]
        for cycle, rows in enumerate(windows[::2]):
            controls = [f"{cycle} {label}" for label in labels] if mode == "reactivate" else labels
            gates = [s[0] for s in rows[1:] if s[0] in checkpoints]
            for label, total, events in held_batches(rows, controls, 1_000_000_000, checkpoints=gates):
                if any(e["name"] != "CBPCPlayerCollisionWithMaleEvent" for e in events):
                    raise ValueError("Unexpected contact event type")
                nodes = [e["stringArg"] for e in events]
                hits.append(dict(label=label, fresh=total, held=nodes, chest=nodes.count("CLAWContactChestReceiver")))
        result["windowTotals"] = [rows[-1][2]["cbpc"]["sequence"] for rows in windows]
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
    print(json.dumps(analyze(Path(sys.argv[1]), *sys.argv[2:]), indent=2))
